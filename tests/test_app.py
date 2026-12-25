import random
import re
import socket
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from app import protocol, remote, simulator
from app.server import Hub, room_stats

AP1, AP2 = b"\x02\xaa\0\0\0\1", b"\x02\xaa\0\0\0\2"


class Home:
    """Runs a Hub on a fake clock with simulated boards."""

    def __init__(self, folder, seed=3):
        self.hub, self.now, self.rng, self.seq = Hub(Path(folder)), 1000.0, random.Random(seed), 0

    def run(self, seconds, moving=(), nodes=2, ap=AP1, csi=True):
        seen = {}
        for step in range(int(seconds * 25)):
            self.now += 0.04
            self.seq += 1
            for n in range(nodes):
                body = simulator.make_csi(self.rng, n, self.now, n in moving) if csi else b""
                self.hub.receive(protocol.encode(bytes((2, 0, 0, 0, 0, n + 1)), ap, -50, 6, 0,
                                                 self.seq, 0, body), self.now)
            if step % 6 == 0:
                self.hub.tick(self.now, 1.7e9 + self.now)
                for i, s in enumerate(self.statuses()):
                    seen.setdefault(i, set()).add(s)
        return seen

    def statuses(self):
        return [r["status"] for r in self.hub.state(self.now, 0)["rooms"]]

    def learn(self, **kw):
        self.run(65, **kw)


class AppTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.home = Home(tmp.name)

    def test_wire_format_matches_firmware(self):
        source = (Path(__file__).parent.parent / "firmware/main/motion_node.c").read_text()
        total = int(re.search(r"sizeof\(packet_t\) == (\d+)", source).group(1))
        self.assertEqual(total, protocol.HEADER.size + protocol.CSI_BYTES)

    def test_bad_packets_are_ignored(self):
        good = protocol.encode(b"\2\0\0\0\0\1", AP1, -50, 6, 0, 1, 0, bytes(128))
        for bad in (b"", b"hello", good[:-1], good + b"x", b"XXXX" + good[4:]):
            self.assertIsNone(protocol.decode(bad))
        self.assertIsNotNone(protocol.decode(good))
        self.assertIsNone(protocol.amplitudes(bytes(128)))

    def test_learns_before_judging(self):
        self.home.run(5, moving={0})
        self.assertEqual(self.home.statuses(), ["learning"] * 2)

    def test_detects_motion_in_the_right_room_only(self):
        self.home.run(3)
        self.home.learn()
        self.assertEqual(self.home.run(120), {0: {"still"}, 1: {"still"}})
        seen = self.home.run(6, moving={1})
        self.assertEqual(seen[0], {"still"})
        self.assertIn("motion", seen[1])
        self.home.run(8)
        self.assertEqual(self.home.statuses(), ["still", "still"])
        kinds = [(e["room"], e["kind"]) for e in self.home.hub.events]
        self.assertEqual(kinds, [("Room 2", "clear"), ("Room 2", "motion")])

    def test_recovers_if_someone_moves_while_learning(self):
        self.home.learn(moving={0})
        self.home.run(60)
        self.assertEqual(self.home.statuses(), ["still"] * 2)
        self.assertIn("motion", self.home.run(6, moving={0})[0])

    def test_long_movement_does_not_hide_itself(self):
        self.home.learn()
        self.home.run(230, moving={0})
        self.assertEqual(self.home.statuses(), ["motion", "still"])

    def test_learns_each_access_point_once(self):
        self.home.learn()
        self.home.run(4, ap=AP2)
        self.assertEqual(self.home.statuses(), ["learning"] * 2)
        self.home.learn(ap=AP2)
        self.assertEqual(self.home.statuses(), ["still"] * 2)
        self.home.run(4, ap=AP1)
        self.assertEqual(self.home.statuses(), ["still"] * 2)

    def test_no_csi_and_offline(self):
        self.home.run(4, csi=False)
        self.assertEqual(self.home.statuses(), ["no_signal"] * 2)
        self.home.run(6, nodes=1)
        self.assertEqual(self.home.statuses(), ["learning", "offline"])

    def test_names_and_levels_survive_restart(self):
        self.home.run(3)
        self.home.learn()
        self.home.hub.rename("02:00:00:00:00:01", "Kitchen")
        again = Home(self.folder)
        again.run(4)
        self.assertEqual(again.statuses(), ["still"] * 2)
        self.assertEqual(again.hub.state(0, 0)["rooms"][0]["name"], "Kitchen")

    def test_occupied_share_ignores_unknown_time(self):
        # 10 min unknown, 10 min still, 1 s of movement, then still: occupied for 30 s.
        history = [(t, None) for t in range(600)] + [(t, t == 1200) for t in range(600, 1800)]
        share, bars = room_stats(history, 1800)
        self.assertAlmostEqual(share, 30 / 1200)
        self.assertIsNone(bars[0])
        self.assertEqual((bars[30], bars[38], max(bars[41:])), (0, 0, 0))
        self.assertEqual(sum(b is not None and b > 0 for b in bars), 2 if bars[39] and bars[40] else 1)
        self.assertEqual(room_stats([], 1800)[0], None)

    def test_stats_survive_restart(self):
        mac, start = "02:00:00:00:00:01", time.time()
        self.home.hub._node(mac)
        self.home.hub._save()
        rows = ["time,mac,room,status,score,threshold,samples_per_s,rssi"]
        for ago in range(100, 0, -1):
            stamp = datetime.fromtimestamp(start - ago).isoformat(timespec="seconds")
            rows.append("%s,%s,Room 1,%s,0.1,0.1,25,-50" % (stamp, mac, "motion" if ago > 60 else "still"))
        rows.append("2026-")   # cut short by an unplugged drive
        day = datetime.fromtimestamp(start).strftime("%Y-%m-%d")
        (Path(self.folder) / ("scores-%s.csv" % day)).write_text("\n".join(rows))
        room = Hub(Path(self.folder)).state(time.monotonic(), time.time())["rooms"][0]
        self.assertAlmostEqual(room["last_motion_ago"], 61, delta=3)
        self.assertAlmostEqual(room["occupied_30min"], 0.7, delta=0.05)

    def test_manual_threshold(self):
        mac = "02:00:00:00:00:01"
        self.home.learn()
        automatic = self.home.hub.nodes[mac].threshold
        self.home.hub.set_threshold(mac, 0.9)
        self.assertEqual(self.home.run(6, moving={0})[0], {"still"})   # too high to trigger
        self.assertEqual(Hub(Path(self.folder)).nodes[mac].threshold, 0.9)
        for bad in (0, 5, float("nan"), "x"):
            with self.assertRaises(ValueError):
                self.home.hub.set_threshold(mac, bad)
        self.home.hub.set_threshold(mac, None)
        self.assertAlmostEqual(self.home.hub.nodes[mac].threshold, automatic, delta=0.01)
        self.assertIn("motion", self.home.run(6, moving={0})[0])

    def test_health_packet(self):
        health = (900, 800, 1, 2, 3)
        data = protocol.encode(b"\2\0\0\0\0\1", AP1, -50, 6, 0, 1, 0, protocol.HEALTH.pack(*health))
        packet = protocol.decode(data)
        self.assertEqual((packet.health, packet.csi), (health, b""))
        source = (Path(__file__).parent.parent / "firmware/main/motion_node.c").read_text()
        size = int(re.search(r"sizeof\(health_t\) == (\d+)", source).group(1))
        self.assertEqual(size, protocol.HEALTH.size)
        self.home.hub.receive(data, self.home.now, "10.0.0.9")
        self.assertEqual(self.home.hub.address_of("02:00:00:00:00:01"), "10.0.0.9")
        self.assertEqual(self.home.hub.online_addresses(self.home.now), ["10.0.0.9"])
        self.assertEqual(self.home.hub.online_addresses(self.home.now + 60), [])
        self.home.run(11)
        self.assertTrue(list(Path(self.folder).glob("health-*.csv")))

    def test_remote_command_is_signed(self):
        image, key, got = b"firmware" * 500, b"k" * 64, {}
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)

        def board():
            sock, _ = server.accept()
            with sock, sock.makefile("rb") as f:
                sock.sendall(b"n" * 16)
                got["head"], got["image"] = f.read(69), f.read(len(image))
                sock.sendall(b"OK")
        thread = threading.Thread(target=board)
        thread.start()
        with mock.patch.object(remote, "load_key", return_value=key):
            remote.send_command("127.0.0.1", b"U", image, server.getsockname()[1])
        thread.join(5)
        self.assertEqual(got["image"], image)
        self.assertEqual(got["head"], remote.sign(key, b"n" * 16, b"U", image))
        self.assertNotEqual(got["head"], remote.sign(key, b"m" * 16, b"U", image))


if __name__ == "__main__":
    unittest.main()
