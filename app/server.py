"""Receives board data, detects motion, and serves the dashboard.

  python3 -m app              real boards
  python3 -m app --simulate   two fake rooms, no hardware needed
"""
import argparse
import csv
import json
import os
import socket
import threading
import time
import re
from collections import deque
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from . import remote, simulator
from .detector import Detector
from .protocol import (BEACON, WHO, BEACON_PORT, decode_hello, BLOCKED, DATA_PORT, HAS_RELAY, HAS_TEMP, LIGHT_ON, SENSOR_FAILED,
                       Device, amplitudes, decode)

ROOT = Path(__file__).resolve().parent.parent
MAX_NODES = 16
TICK_S = 0.25
HISTORY_S = 1800        # the dashboard's stats cover the last 30 minutes
OCCUPIED_S = 30         # a room counts as occupied this long after movement
TIMELINE_BARS = 60
SYNC_RETRY_S = 600      # how often to retry reading the settings stored on a board


def room_stats(history: Iterable[Tuple[float, Optional[bool]]], wall: float) -> Tuple[Optional[float], List[Optional[float]]]:
    """Share of the last 30 minutes a room was occupied, overall and per timeline bar.

    History holds (time, moving), where moving is None if the board couldn't tell.
    Those seconds are left out instead of counting as empty.
    """
    width = HISTORY_S / TIMELINE_BARS
    occupied, measured = [0] * TIMELINE_BARS, [0] * TIMELINE_BARS
    last_motion = float("-inf")
    for t, moving in history:
        if moving:
            last_motion = t
        bar = TIMELINE_BARS - 1 - int(max(0.0, wall - t) // width)
        if moving is None or bar < 0:
            continue
        measured[bar] += 1
        occupied[bar] += t - last_motion < OCCUPIED_S
    total = sum(measured)
    return (sum(occupied) / total if total else None,
            [o / m if m else None for o, m in zip(occupied, measured)])


class Hub:
    """All shared state. Every public method takes the lock."""

    def __init__(self, data_dir: Path) -> None:
        self.lock = threading.Lock()
        self.data_dir = data_dir
        self.config_path = data_dir / "config.json"
        self.nodes: Dict[str, Detector] = {}
        self.names: Dict[str, str] = {}
        self.history: Dict[str, deque] = {}
        self.events: deque = deque(maxlen=100)
        self.addresses: Dict[str, str] = {}
        self.health: Dict[str, Tuple[int, ...]] = {}   # only from firmware that can be controlled
        self.devices: Dict[str, Device] = {}
        self.firmware: Dict[str, str] = {}   # boards that announced themselves, and their version
        self.stores_settings: Dict[str, bool] = {}   # False: the board's firmware is too old
        self._synced_at: Dict[str, float] = {}
        self.device_lock = threading.Lock()   # one settings change at a time, outside self.lock
        self._last_health = 0.0
        self._last_save: Optional[float] = None
        self._last_row = 0.0
        self._peak: Dict[str, float] = {}
        self._seen_motion: Dict[str, bool] = {}
        self._was_motion: Dict[str, bool] = {}
        data_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(str(data_dir), 0o700)   # records when people are home
        self._load()
        self._load_history(time.monotonic(), time.time())

    def _load(self) -> None:
        if not self.config_path.exists():
            return
        for mac, saved in json.loads(self.config_path.read_text())["nodes"].items():
            d = self._node(mac)
            self.names[mac] = saved["name"]
            d.remember(saved.get("quiet", {}))
            d.manual = saved.get("manual")

    def _load_history(self, now: float, wall: float) -> None:
        """Refill the stats from the saved scores, so a restart doesn't reset them."""
        today = datetime.fromtimestamp(wall)
        for day in (today - timedelta(days=1), today):
            path = self.data_dir / ("scores-%s.csv" % day.strftime("%Y-%m-%d"))
            if not path.exists():
                continue
            with open(str(path), newline="") as f:
                for row in csv.DictReader(f):
                    if row["mac"] not in self.nodes:
                        continue
                    moving = {"motion": True, "still": False}.get(row["status"])
                    try:
                        t = datetime.fromisoformat(row["time"]).timestamp()
                    except (TypeError, ValueError):
                        continue   # a line cut short when the drive was unplugged
                    if t > wall:
                        continue
                    if moving:
                        self.nodes[row["mac"]].last_motion = now - (wall - t)
                    if wall - t < HISTORY_S:
                        self.history[row["mac"]].append((t, moving))

    def _save(self) -> None:
        nodes = {mac: {"name": self.names[mac], "quiet": d.quiet, "manual": d.manual}
                 for mac, d in self.nodes.items()}
        tmp = self.config_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"nodes": nodes}, indent=2))
        tmp.replace(self.config_path)

    def _node(self, mac: str) -> Detector:
        if mac not in self.nodes:
            self.nodes[mac] = Detector()
            self.names[mac] = "Room %d" % len(self.nodes)
            self.history[mac] = deque(maxlen=HISTORY_S)
        return self.nodes[mac]

    def receive(self, data: bytes, now: float, address: str = "") -> None:
        hello = decode_hello(data)
        if hello:
            self._hello(hello, now, address)
            return
        packet = decode(data)
        if packet is None:
            return
        amps = amplitudes(packet.csi) if packet.csi else None
        with self.lock:
            if packet.mac not in self.nodes:
                if len(self.nodes) >= MAX_NODES:
                    return
                self._node(packet.mac)
                self._save()
            self.addresses[packet.mac] = address
            if packet.health:
                self.health[packet.mac] = packet.health
                self.devices[packet.mac] = packet.device
                if (address and self.stores_settings.get(packet.mac) is not True
                        and now - self._synced_at.get(packet.mac, float("-inf")) >= SYNC_RETRY_S):
                    self._synced_at[packet.mac] = now
                    threading.Thread(target=self.sync_name, args=(packet.mac, address), daemon=True).start()
            self.nodes[packet.mac].add(now, packet, amps)

    def tick(self, now: float, wall: float) -> None:
        with self.lock:
            for mac, d in self.nodes.items():
                status = d.evaluate(now)
                moving = status == "motion"
                if moving != self._was_motion.get(mac, False):
                    self._was_motion[mac] = moving
                    self._event(wall, mac, "motion" if moving else "clear")
                if d.score is not None:
                    self._peak[mac] = max(self._peak.get(mac, 0.0), d.score)
                self._seen_motion[mac] = self._seen_motion.get(mac, False) or moving
            if now - self._last_row >= 1.0:
                self._last_row = now
                self._log_second(now, wall)
            if now - self._last_health >= 10.0:
                self._last_health = now
                self._log_health(now, wall)
            if self._last_save is None:
                self._last_save = now
            elif now - self._last_save >= 60.0:   # keep what was learned across restarts
                self._last_save = now
                self._save()

    def _event(self, wall: float, mac: str, kind: str) -> None:
        event = {"time": wall, "room": self.names[mac], "kind": kind}
        self.events.appendleft(event)
        with open(str(self.data_dir / "events.jsonl"), "a") as f:
            f.write(json.dumps(event) + "\n")

    def _log_health(self, now: float, wall: float) -> None:
        stamp = datetime.fromtimestamp(wall)
        path = self.data_dir / ("health-%s.csv" % stamp.strftime("%Y-%m-%d"))
        rows = [[stamp.isoformat(timespec="seconds"), mac, d.status(now), d.bssid, d.rate, *self.health[mac]]
                for mac, d in self.nodes.items() if mac in self.health and d.status(now) != "offline"]
        if not rows:
            return
        new = not path.exists()
        with open(str(path), "a", newline="") as f:
            out = csv.writer(f)
            if new:
                out.writerow(["time", "mac", "status", "access_point", "samples_per_s", "frames", "ping_replies",
                              "reset_reason", "self_restarts", "self_reconnects"])
            out.writerows(rows)

    def _hello(self, hello, now: float, address: str) -> None:
        """A board announced itself: add it, and use the name stored on it."""
        with self.lock:
            if hello.mac not in self.nodes:
                if len(self.nodes) >= MAX_NODES:
                    return
                self._node(hello.mac)
                self._event(time.time(), hello.mac, "found")
            if hello.name and self.names[hello.mac] != hello.name:
                self.names[hello.mac] = hello.name
            self._save()
            self.firmware[hello.mac] = hello.firmware
            self.addresses[hello.mac] = address
            old = self.devices.get(hello.mac)
            self.devices[hello.mac] = Device(hello.board, hello.flags, old.celsius if old else 0)
            self.stores_settings[hello.mac] = True   # every firmware that announces itself stores settings
            if not hello.name and address:   # nothing stored yet: store this app's name
                threading.Thread(target=self.sync_name, args=(hello.mac, address), daemon=True).start()

    def sync_name(self, mac: str, address: str) -> None:
        """The name stored on the board wins. If it has none yet, store this app's name on it."""
        try:
            with self.device_lock:
                _, saved = remote.read_settings(address)
                if saved["name"]:
                    with self.lock:
                        if self.names.get(mac) != saved["name"]:
                            self.names[mac] = saved["name"]
                            self._save()
                else:
                    with self.lock:
                        name = self.names[mac]
                    remote.write_settings(address, name, saved["rules"])
            supported = True
        except ValueError:
            supported = False   # older firmware refuses the command
        except OSError:
            return              # not reachable now; try again later
        with self.lock:
            self.stores_settings[mac] = supported

    def read_device(self, mac: str) -> dict:
        address = self.address_of(mac)
        with self.device_lock:
            clock, saved = remote.read_settings(address)
        with self.lock:
            self.stores_settings[mac] = True
        return dict(saved, clock=clock or None)

    def store_name(self, mac: str) -> None:
        """Copy the app's name for a board to the board, keeping its schedule."""
        address = self.address_of(mac)
        with self.device_lock:
            _, saved = remote.read_settings(address)
            with self.lock:
                name = self.names[mac]
            remote.write_settings(address, name, saved["rules"])

    def set_schedule(self, mac: str, rules: list) -> None:
        if not isinstance(rules, list) or len(rules) > 16:
            raise ValueError("At most 16 scheduled times.")
        clean = []
        for rule in rules:
            days, at, on = rule["days"], rule["time"], rule["on"]
            match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", str(at))
            if (not match or not isinstance(on, bool) or not isinstance(days, list) or not days
                    or not all(isinstance(d, int) and 0 <= d <= 6 for d in days)):
                raise ValueError("Each scheduled time needs at least one day, a time and on or off.")
            clean.append({"days": days, "minute": int(match.group(1)) * 60 + int(match.group(2)), "on": on})
        address = self.address_of(mac)
        with self.lock:
            name = self.names[mac]
        with self.device_lock:
            remote.write_settings(address, name, clean)

    def online_addresses(self, now: float) -> List[str]:
        with self.lock:
            return [self.addresses[mac] for mac, d in self.nodes.items()
                    if self.addresses.get(mac) and d.status(now) != "offline"]

    def address_of(self, mac: str) -> str:
        with self.lock:
            if (mac not in self.health and mac not in self.firmware) or not self.addresses.get(mac):
                raise ValueError("This board needs the new firmware first.")
            return self.addresses[mac]

    def _log_second(self, now: float, wall: float) -> None:
        stamp = datetime.fromtimestamp(wall)
        path = self.data_dir / ("scores-%s.csv" % stamp.strftime("%Y-%m-%d"))
        new = not path.exists()
        with open(str(path), "a", newline="") as f:
            out = csv.writer(f)
            if new:
                out.writerow(["time", "mac", "room", "status", "score", "threshold", "samples_per_s", "rssi"])
            for mac, d in self.nodes.items():
                peak = self._peak.get(mac)
                status = d.status(now)
                judged = status in ("motion", "still")
                self.history[mac].append((wall, self._seen_motion.get(mac, False) if judged else None))
                if status != "offline":
                    out.writerow([stamp.isoformat(timespec="seconds"), mac, self.names[mac], status,
                                  "" if peak is None else "%.5f" % peak,
                                  "" if d.threshold is None else "%.5f" % d.threshold, d.rate, d.rssi])
        self._peak.clear()
        self._seen_motion.clear()

    def set_threshold(self, mac: str, value: Optional[float]) -> None:
        """Use a fixed threshold, or None to go back to automatic. Learning carries on either way."""
        if value is not None:
            value = float(value)
            if not 0.001 <= value <= 1:   # also rejects NaN
                raise ValueError("The threshold must be between 0.001 and 1.")
        with self.lock:
            if mac not in self.nodes:
                raise ValueError("Unknown board.")
            self.nodes[mac].manual = value
            self._save()

    def rename(self, mac: str, name: str) -> None:
        name = name.strip()[:40]
        with self.lock:
            if mac not in self.nodes or not name:
                raise ValueError("Unknown board or empty name.")
            self.names[mac] = name
            self._save()

    def state(self, now: float, wall: float) -> dict:
        with self.lock:
            rooms = []
            for mac, d in self.nodes.items():
                device = self.devices.get(mac, Device("", 0, 0))
                flags = device.flags
                occupied, timeline = room_stats(self.history[mac], wall)
                rooms.append({
                    "mac": mac, "name": self.names[mac], "status": d.status(now),
                    "ratio": d.score / d.threshold if d.score is not None and d.threshold else None,
                    "rate": d.rate, "rssi": d.rssi, "channel": d.channel, "simulated": d.simulated,
                    "address": self.addresses.get(mac, ""), "can_control": mac in self.health,
                    "last_motion_ago": None if d.last_motion is None else now - d.last_motion,
                    "quiet": d.quiet.get(d.bssid), "threshold": d.threshold,
                    "automatic": d.manual is None,
                    "board": device.board, "firmware": self.firmware.get(mac, ""), "stores_settings": self.stores_settings.get(mac),
                    "light": bool(flags & LIGHT_ON) if flags & HAS_RELAY else None,   # None = no relay
                    "light_blocked": bool(flags & BLOCKED), "sensor_failed": bool(flags & SENSOR_FAILED),
                    "celsius": device.celsius if flags & HAS_TEMP else None,
                    "occupied_30min": occupied, "timeline": timeline,
                })
            return {
                "now": wall, "rooms": rooms, "events": list(self.events)[:30],
            }


def make_handler(hub: Hub, port: int):
    allowed_hosts = {"localhost:%d" % port, "127.0.0.1:%d" % port}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def reply(self, code: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def trusted(self) -> bool:
            # Stops other websites in the browser from reading or changing this data.
            if self.headers.get("Host") in allowed_hosts:
                return True
            self.reply(403, b'{"error":"Open this page at localhost."}')
            return False

        def do_GET(self) -> None:
            if not self.trusted():
                return
            if self.path == "/":
                self.reply(200, (ROOT / "app" / "dashboard.html").read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/state":
                self.reply(200, json.dumps(hub.state(time.monotonic(), time.time())).encode())
            elif urlparse(self.path).path == "/api/device":
                # Read live from the board, so the page shows what the board will actually do.
                try:
                    mac = parse_qs(urlparse(self.path).query)["mac"][0]
                    self.reply(200, json.dumps(hub.read_device(mac)).encode())
                except (KeyError, ValueError, OSError) as e:
                    self.reply(400, json.dumps({"error": str(e) or "Can't reach the board."}).encode())
            else:
                self.reply(404, b'{"error":"Not found"}')

        def do_POST(self) -> None:
            if not self.trusted():
                return
            if self.headers.get("Content-Type") != "application/json":
                self.reply(415, b'{"error":"JSON required"}')
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 <= length <= 10000:
                    raise ValueError("Request too large.")
                body = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/api/restart":
                    remote.restart(hub.address_of(str(body["mac"])))
                elif self.path == "/api/light":
                    if not isinstance(body["on"], bool):
                        raise ValueError("on must be true or false.")
                    remote.set_light(hub.address_of(str(body["mac"])), body["on"])
                elif self.path == "/api/threshold":
                    hub.set_threshold(str(body["mac"]), body["value"])
                elif self.path == "/api/rename":
                    mac = str(body["mac"])
                    hub.rename(mac, str(body["name"]))
                    if hub.stores_settings.get(mac):
                        try:
                            hub.store_name(mac)
                        except (ValueError, OSError) as e:
                            raise ValueError("Renamed here, but couldn't save the name on the board: %s" % e)
                elif self.path == "/api/schedule":
                    hub.set_schedule(str(body["mac"]), body["rules"])
                else:
                    self.reply(404, b'{"error":"Not found"}')
                    return
                self.reply(200, b'{"ok":true}')
            except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
                self.reply(400, json.dumps({"error": str(e)}).encode())

    return Handler


def receive_loop(hub: Hub, sock: socket.socket) -> None:
    while True:
        data, sender = sock.recvfrom(2048)
        hub.receive(data, time.monotonic(), sender[0])


def tick_loop(hub: Hub) -> None:
    while True:
        hub.tick(time.monotonic(), time.time())
        time.sleep(TICK_S)


def traffic_loop(hub: Hub) -> None:
    """Send each board 25 tiny packets a second.

    The access point relays them, and the board measures that signal. Routers may stop
    answering the boards' own pings, so those can't be relied on. Boards ignore the content.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    while True:
        for address in hub.online_addresses(time.monotonic()):
            try:
                sock.sendto(b"tick", (address, BEACON_PORT))
            except OSError:
                pass   # a board or the network is briefly away; the next packet tries again
        time.sleep(0.04)


def beacon_loop() -> None:
    """Announce this computer so boards know where to send data."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    failing = False
    count = 0
    while True:
        try:
            if count % 30 == 0:   # at start, then every minute: boards reply with an announcement
                sock.sendto(WHO, ("255.255.255.255", BEACON_PORT))
            count += 1
            sock.sendto(BEACON, ("255.255.255.255", BEACON_PORT))
            failing = False
        except OSError as e:
            if not failing:
                print("Can't announce on the network (%s); retrying." % e, flush=True)
            failing = True
        time.sleep(2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Wi-Fi motion detection by room")
    parser.add_argument("--simulate", action="store_true", help="use two fake rooms")
    parser.add_argument("--port", type=int, default=8080, help="dashboard port")
    args = parser.parse_args()

    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        udp.bind(("127.0.0.1" if args.simulate else "0.0.0.0", DATA_PORT))
    except OSError as e:
        raise SystemExit("Can't use UDP port %d (%s). Is the app already running?" % (DATA_PORT, e))
    hub = Hub(ROOT / ("data-sim" if args.simulate else "data"))
    try:
        web = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(hub, args.port))
    except OSError as e:
        raise SystemExit("Can't use port %d (%s). Try --port 8081." % (args.port, e))
    web.daemon_threads = True

    def spawn(target, *a) -> None:
        def guarded() -> None:
            # A dead worker would leave a dashboard that looks fine but never updates.
            try:
                target(*a)
            except Exception:
                import traceback
                traceback.print_exc()
                os._exit(1)
        threading.Thread(target=guarded, daemon=True).start()

    spawn(receive_loop, hub, udp)
    if args.simulate:
        spawn(simulator.run, threading.Event())
    else:
        spawn(beacon_loop)
        spawn(traffic_loop, hub)
    spawn(tick_loop, hub)

    print("Dashboard: http://localhost:%d%s" % (args.port, "  (SIMULATED DATA)" if args.simulate else ""),
          flush=True)
    try:
        web.serve_forever()
    except KeyboardInterrupt:
        pass
