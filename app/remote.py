"""Restarts boards, switches their lights and updates their firmware over Wi-Fi.

  python3 -m app.remote update FILE.bin     every online board of the type the file was built for

Commands are signed with the key in firmware/main/ota_key.h (see control_t in motion_node.c).
"""
import hashlib
import hmac
import json
import re
import socket
import struct
import sys
import time
import urllib.request
from pathlib import Path

from typing import Dict, List, Tuple

from .protocol import CLOCK, CONTROL_PORT, SETTINGS, decode_settings, encode_settings

KEY_FILE = Path(__file__).resolve().parent.parent / "firmware" / "main" / "ota_key.h"


def load_key() -> bytes:
    match = re.search(r'OTA_KEY "(\w+)"', KEY_FILE.read_text())
    if not match:
        raise ValueError("No key found in %s" % KEY_FILE)
    return match.group(1).encode()


def image_board(image: bytes) -> str:
    """The board a firmware file was built for, from the project name ESP-IDF stores in it."""
    if len(image) < 112 or image[32:36] != b"\x32\x54\xcd\xab":
        raise ValueError("This isn't a firmware file.")
    name = image[80:112].split(b"\0")[0].decode("ascii", "replace")
    if not name.startswith("motion-"):
        raise ValueError("This firmware doesn't say which board it is for.")
    return name[len("motion-"):]


def sign(key: bytes, nonce: bytes, command: bytes, image: bytes, value: int = 0) -> bytes:
    fields = struct.pack("<cI32s", command, len(image) or value, hashlib.sha256(image).digest())
    return fields + hmac.new(key, nonce + fields, hashlib.sha256).digest()


def _receive(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            raise ValueError("The board refused the command.")
        data += part
    return data


def send_command(address: str, command: bytes, image: bytes = b"", port: int = CONTROL_PORT,
                 value: int = 0, reply: int = 0) -> bytes:
    with socket.create_connection((address, port), timeout=5) as sock:
        sock.settimeout(60 if image else 5)
        nonce = _receive(sock, 16)
        sock.sendall(sign(load_key(), nonce, command, image, value) + image)
        if _receive(sock, 2) != b"OK":
            raise ValueError("The board refused the command. It may need newer firmware.")
        return _receive(sock, reply) if reply else b""


def restart(address: str) -> None:
    send_command(address, b"R")


def set_light(address: str, on: bool) -> None:
    send_command(address, b"L", value=int(on))


def local_time_zone() -> str:
    """This Mac's time zone as a POSIX rule, which the device can follow by itself.

    The last line of /etc/localtime holds it, e.g. "PST8PDT,M3.2.0,M11.1.0".
    """
    try:
        raw = Path("/etc/localtime").read_bytes()
        rule = raw.rstrip(b"\n").rsplit(b"\n", 1)[-1].decode("ascii")
        if raw.startswith(b"TZif") and 0 < len(rule) < 48 and rule.isprintable():
            return rule
    except (OSError, UnicodeDecodeError):
        pass
    return "UTC0"


def read_settings(address: str) -> Tuple[int, Dict]:
    """The device's clock (0 = not set) and the settings stored on it."""
    data = send_command(address, b"G", reply=CLOCK.size + SETTINGS.size)
    return CLOCK.unpack_from(data)[0], decode_settings(data[CLOCK.size:])


def write_settings(address: str, name: str, rules: List[Dict]) -> None:
    """Store the name and schedule on the device. Also sends this Mac's time zone and clock."""
    message = CLOCK.pack(int(time.time())) + encode_settings(name, local_time_zone(), rules)
    send_command(address, b"S", message)


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[1] != "update":
        raise SystemExit(__doc__)
    image = Path(sys.argv[2]).read_bytes()
    board = image_board(image)
    with urllib.request.urlopen("http://localhost:8080/api/state") as reply:
        rooms = json.load(reply)["rooms"]
    failed = False
    for room in rooms:
        if room["status"] == "offline" or not room["can_control"]:
            print("%s: skipped (offline, or needs one USB flash first)" % room["name"])
            failed = True
            continue
        if room["board"] != board:
            print("%s: skipped (it is a %s, this firmware is for %s)" % (room["name"], room["board"], board))
            continue
        print("%s: updating..." % room["name"], flush=True)
        try:
            send_command(room["address"], b"U", image)
            print("%s: done, restarting" % room["name"])
        except (OSError, ValueError) as e:
            print("%s: failed (%s)" % (room["name"], e))
            failed = True
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
