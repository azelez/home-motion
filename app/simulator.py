"""Fake boards that send realistic packets, for trying the app without hardware."""
import math
import random
import socket
import threading
import time

from .protocol import CSI_BYTES, DATA_PORT, FLAG_SIMULATED, encode

CALM_START_S = 75      # still long enough for learning the quiet level
WALK_S, PAUSE_S = 8, 7


def moving_node(elapsed: float, nodes: int):
    """Which simulated room has movement right now, or None."""
    t = elapsed - CALM_START_S
    if t < 0:
        return None
    turn, into = divmod(t, WALK_S + PAUSE_S)
    return int(turn) % nodes if into < WALK_S else None


def make_csi(rng: random.Random, node: int, elapsed: float, moving: bool) -> bytes:
    gain = rng.choice((0.8, 1.0, 1.25))   # automatic gain steps
    out = bytearray(CSI_BYTES)
    for i in range(64):
        re = 28 + 9 * math.sin(i / 7 + node)
        im = 9 * math.cos(i / 5 + node)
        if moving:
            # A reflection whose path length changes as the person walks.
            phase = 2 * math.pi * 2.3 * elapsed + i / 6
            re += 9 * math.cos(phase)
            im += 9 * math.sin(phase)
        for j, v in enumerate((im, re)):
            value = int(round(gain * (v + rng.gauss(0, 0.7))))
            out[2 * i + j] = max(-128, min(127, value)) & 0xFF
    return bytes(out)


def run(stop: threading.Event, nodes: int = 2, port: int = DATA_PORT) -> None:
    rng = random.Random(1)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    start, seq = time.monotonic(), 0
    while not stop.wait(0.04):
        elapsed = time.monotonic() - start
        walking = moving_node(elapsed, nodes)
        for n in range(nodes):
            csi = make_csi(rng, n, elapsed, walking == n)
            mac = bytes((2, 0, 0, 0, 0, n + 1))
            sock.sendto(encode(mac, b"\x02\xaa\0\0\0\1", -50 - 4 * n, 6, FLAG_SIMULATED,
                               seq, int(elapsed * 1000), csi), ("127.0.0.1", port))
        seq += 1
    sock.close()
