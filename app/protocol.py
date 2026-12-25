"""UDP packet format sent by the boards (packet_t in firmware/main/motion_node.c)."""
import math
import struct
from typing import Dict, List, NamedTuple, Optional, Tuple

DATA_PORT = 5566
BEACON_PORT = 5567
CONTROL_PORT = 5568
BEACON = b"HOME-MOTION-APP"   # app to boards: "send your data here"
WHO = b"HOME-MOTION-WHO"      # app to boards: "announce yourselves"

# magic, mac, bssid, rssi, channel, flags, reserved, seq, uptime_ms, dropped, csi_len
HEADER = struct.Struct("<4s6s6sbBBBIIIH")
MAGIC = b"HMC1"
CSI_BYTES = 128
# Status packets carry health_t: frames, ping replies, reset reason, restarts, reconnects.
HEALTH = struct.Struct("<IIBBH")
# Newer firmware adds the rest of status_t: board folder name, device flags, temperature.
DEVICE = struct.Struct("<24sBb")
HAS_RELAY, LIGHT_ON, BLOCKED, HAS_TEMP, SENSOR_FAILED = 0x01, 0x02, 0x04, 0x08, 0x10   # device.h
FIRST_BOARD = "devkit-esp32"   # what firmware without a board name runs on
FLAG_SIMULATED = 0x80

# Settings stored on the device (settings_t in firmware/main/schedule.h, settings_msg_t in settings.h):
# version, name, time zone, number of rules, rules. Each rule: days (bit 0 = Sunday), minute of the day, on.
RULE = struct.Struct("<BHB")
MAX_RULES = 16
SETTINGS = struct.Struct("<B40s48sB%ds" % (MAX_RULES * RULE.size))
SETTINGS_VERSION = 1
CLOCK = struct.Struct("<I")   # comes before the settings in both directions


def _text(value: str, size: int) -> bytes:
    """Zero-terminated UTF-8 that fits, without cutting a character in half."""
    return value.encode()[:size - 1].decode("utf-8", "ignore").encode()


def encode_settings(name: str, time_zone: str, rules: List[Dict]) -> bytes:
    if len(rules) > MAX_RULES:
        raise ValueError("At most %d scheduled times." % MAX_RULES)
    if len(time_zone.encode()) >= 48:
        raise ValueError("Time zone too long.")
    packed = b"".join(RULE.pack(sum(1 << d for d in set(r["days"])), r["minute"], int(r["on"])) for r in rules)
    return SETTINGS.pack(SETTINGS_VERSION, _text(name, 40), _text(time_zone, 48), len(rules), packed)


def decode_settings(data: bytes) -> Dict:
    version, name, time_zone, count, packed = SETTINGS.unpack(data)
    rules = []
    for i in range(min(count, MAX_RULES)):
        days, minute, on = RULE.unpack_from(packed, i * RULE.size)
        rules.append({"days": [d for d in range(7) if days >> d & 1], "minute": minute, "on": bool(on)})
    text = lambda raw: raw.split(b"\0")[0].decode("utf-8", "replace")
    return {"name": text(name), "timezone": text(time_zone), "rules": rules}


# The legacy training field uses subcarriers 1..26 and -26..-1 (stored at 38..63).
# Subcarrier 1 is dropped because the ESP32 can corrupt the first four bytes.
SUBCARRIERS = list(range(2, 27)) + list(range(38, 64))


# Announcement from a board (hello_t in motion_node.c)
HELLO = struct.Struct("<4sB6sB24s32s40sI")
HELLO_MAGIC = b"HMH1"


class Hello(NamedTuple):
    mac: str
    flags: int
    board: str
    firmware: str
    name: str
    uptime_ms: int


def decode_hello(data: bytes) -> Optional[Hello]:
    if len(data) != HELLO.size or data[:4] != HELLO_MAGIC:
        return None
    _, version, mac, flags, board, firmware, name, uptime = HELLO.unpack(data)
    if version != 1:
        return None
    text = lambda raw: raw.split(b"\0")[0].decode("utf-8", "replace")
    return Hello(_mac(mac), flags, text(board), text(firmware), text(name), uptime)


class Device(NamedTuple):
    board: str = FIRST_BOARD
    flags: int = 0
    celsius: int = 0


class Packet(NamedTuple):
    mac: str
    bssid: str
    rssi: int
    channel: int
    simulated: bool
    seq: int
    uptime_ms: int
    dropped: int
    csi: bytes  # empty for a status packet
    health: Optional[Tuple[int, ...]] = None
    device: Optional[Device] = None


def _mac(raw: bytes) -> str:
    return ":".join("%02x" % b for b in raw)


def decode(data: bytes) -> Optional[Packet]:
    """Parse a datagram, or return None if it is not one of ours."""
    if len(data) < HEADER.size:
        return None
    magic, mac, bssid, rssi, channel, flags, _, seq, uptime, dropped, n = HEADER.unpack_from(data)
    if magic != MAGIC or n not in (0, HEALTH.size, HEALTH.size + DEVICE.size, CSI_BYTES) or len(data) != HEADER.size + n:
        return None
    body = data[HEADER.size:]
    health = device = None
    if n not in (0, CSI_BYTES):
        health, device = HEALTH.unpack_from(body), Device()
        if n > HEALTH.size:
            name, device_flags, celsius = DEVICE.unpack_from(body, HEALTH.size)
            device = Device(name.split(b"\0")[0].decode("ascii", "replace"), device_flags, celsius)
    return Packet(_mac(mac), _mac(bssid), rssi, channel, bool(flags & FLAG_SIMULATED),
                  seq, uptime, dropped, b"" if health else body, health, device)


def encode(mac: bytes, bssid: bytes, rssi: int, channel: int, flags: int, seq: int,
           uptime_ms: int, csi: bytes) -> bytes:
    """Build a packet (used by the simulator and tests)."""
    return HEADER.pack(MAGIC, mac, bssid, rssi, channel, flags, 0, seq, uptime_ms, 0, len(csi)) + csi


def amplitudes(csi: bytes) -> Optional[List[float]]:
    """Per-subcarrier strength, scaled to average 1 to cancel automatic gain changes."""
    iq = struct.unpack("<%db" % CSI_BYTES, csi)
    amps = [math.hypot(iq[2 * i], iq[2 * i + 1]) for i in SUBCARRIERS]
    mean = sum(amps) / len(amps)
    if mean < 0.5:
        return None
    return [a / mean for a in amps]
