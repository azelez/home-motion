"""Turns a stream of CSI samples from one board into a motion decision."""
from collections import deque
from statistics import median
from typing import Deque, Dict, Iterable, List, Optional, Tuple

WINDOW_S = 2.0          # how much recent signal each score looks at
MIN_SAMPLES = 12        # fewer than this in a window is too little to judge
OFFLINE_S = 5.0
HOLD_S = 3.0            # keep reporting motion this long after the last trigger
LEARN_SAMPLES = 60      # seconds of signal needed before judging a new access point
MEMORY_SAMPLES = 1800   # learn from the last 30 minutes
SAVED_WEIGHT = 300      # a level remembered from last time counts as 5 minutes of signal
MOTION_FACTOR = 1.6     # motion is this many times the quiet level; lower = more sensitive
MIN_THRESHOLD = 0.01


def motion_score(samples: List[List[float]]) -> float:
    """Average wobble of the subcarriers around their median. Still air is near 0.

    Medians are used so one corrupted sample does not look like movement.
    """
    total = 0.0
    for series in zip(*samples):
        mid = median(series)
        total += median(abs(v - mid) for v in series)
    return total / len(samples[0])


def quiet_level(scores: Iterable[float]) -> float:
    """Typical score while nothing moves: the 20th percentile.

    An average would rise with every movement and make the detector less sensitive.
    This only rises if there is movement for more than 80% of the remembered time.
    """
    ordered = sorted(scores)
    return ordered[len(ordered) // 5]


class Detector:
    def __init__(self) -> None:
        self.samples: Deque[Tuple[float, List[float]]] = deque()
        self.score: Optional[float] = None
        self.quiet: Dict[str, float] = {}   # access point -> learned quiet level
        self.manual: Optional[float] = None   # set by the user; replaces the automatic threshold
        self._learned: Dict[str, Deque[float]] = {}
        self._next_learn = float("-inf")
        self.bssid = ""
        self.rssi = 0
        self.channel = 0
        self.simulated = False
        self.last_packet = float("-inf")
        self.motion = False
        self.last_motion: Optional[float] = None
        self._above = 0

    def add(self, now: float, packet, amps: Optional[List[float]]) -> None:
        if packet.bssid != self.bssid:
            # A different access point means a different signal path.
            self.samples.clear()
            self.bssid = packet.bssid
        self.last_packet = now
        self.simulated = packet.simulated
        if amps is not None:
            self.rssi, self.channel = packet.rssi, packet.channel
            self.samples.append((now, amps))

    @property
    def rate(self) -> float:
        return len(self.samples) / WINDOW_S

    @property
    def threshold(self) -> Optional[float]:
        if self.manual is not None:
            return self.manual
        quiet = self.quiet.get(self.bssid)
        return None if quiet is None else max(MIN_THRESHOLD, MOTION_FACTOR * quiet)

    def remember(self, quiet: Dict[str, float]) -> None:
        """Start from levels learned in an earlier run."""
        self.quiet = dict(quiet)
        self._learned = {bssid: deque([level] * SAVED_WEIGHT, maxlen=MEMORY_SAMPLES)
                         for bssid, level in quiet.items()}

    def _learn(self, now: float) -> None:
        if self.score is None or now < self._next_learn:
            return
        self._next_learn = max(self._next_learn + 1.0, now + 0.5)   # once a second, without drifting
        scores = self._learned.setdefault(self.bssid, deque(maxlen=MEMORY_SAMPLES))
        scores.append(self.score)
        if len(scores) >= LEARN_SAMPLES:
            self.quiet[self.bssid] = quiet_level(scores)

    def status(self, now: float) -> str:
        if now - self.last_packet > OFFLINE_S:
            return "offline"
        if self.score is None:
            return "no_signal"
        if self.threshold is None:
            return "learning"
        return "motion" if self.motion else "still"

    def evaluate(self, now: float) -> str:
        """Update the score and decision. Call a few times a second."""
        while self.samples and now - self.samples[0][0] > WINDOW_S:
            self.samples.popleft()
        enough = len(self.samples) >= MIN_SAMPLES
        self.score = motion_score([a for _, a in self.samples]) if enough else None

        self._learn(now)

        if self.status(now) not in ("motion", "still"):
            self.motion, self._above = False, 0
        elif self.score > self.threshold:
            self._above += 1
            if self._above >= 2:   # one odd window is not movement
                self.motion, self.last_motion = True, now
        else:
            self._above = 0
            if self.motion and now - self.last_motion > HOLD_S:
                self.motion = False
        return self.status(now)
