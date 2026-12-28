"""What a V2L session takes out of the battery, and how much of it reaches the load.

The car says how much current leaves the pack, and nothing about its socket. What leaves the pack is measured. What
reaches the load is that less what the car uses itself, and no signal gives that: it is an estimate, and is shown as one.

Measured on a B10: 296 W of its own with nothing connected (19 June 2026). Feeding a house through a meter that read
a steady 228 W (28 December 2026), the pack gave 611 W: the car's own share went from 233 to 603 W from one minute to
the next, and single readings jumped from 0.5 to 2.6 A. Hence a floor under the car's own use, because the last reading
before a session can be of a car asleep (84 W that day), and figures taken a minute at a time.
"""
from collections import deque

OWN_W = 300.0        # what the car uses itself, awake
WINDOW_S = 60.0
MAX_GAP_S = 300.0    # a longer silence is counted as nothing: what the car did in it is not known


class Session:
    """One session. `idle_w`: what the pack gave at the last reading before it."""

    def __init__(self, idle_w: float = 0.0):
        self.own_w = max(OWN_W, idle_w)
        self.battery_wh = self.load_wh = 0.0
        self.peak_w = 0.0                    # the highest load, a minute's average like the rest
        self._recent: deque = deque()        # (seconds, watts) of the last minute
        self._frame = None
        self._open_wh = self._open_s = 0.0   # the minute not yet credited to the load

    def add(self, at: float, amps: float | None, volts: float | None, frame=None) -> None:
        """A reading at `at` seconds. `frame` is the car's own time on it: a car that has gone silent is still polled,
        and its last reading comes back each time. It says nothing new, and counts for nothing."""
        if frame is not None and frame == self._frame:
            return
        self._frame = frame
        if self._recent:
            last_at, last_w = self._recent[-1]
            gap = at - last_at
            if 0 < gap <= MAX_GAP_S:
                self.battery_wh += last_w * gap / 3600
                self._open_wh += last_w * gap / 3600
                self._open_s += gap
                if self._open_s >= WINDOW_S:
                    self.settle()
        self._recent.append((at, max(0.0, (amps or 0.0) * (volts or 0.0))))
        while at - self._recent[0][0] >= WINDOW_S:
            self._recent.popleft()
        self.peak_w = max(self.peak_w, self.load_w)

    def settle(self) -> None:
        """Credit the open minute to the load. By the minute, so that readings under the car's own use make up for the
        ones over it, and an armed session with nothing connected adds nothing."""
        self.load_wh += max(0.0, self._open_wh - self.own_w * self._open_s / 3600)
        self._open_wh = self._open_s = 0.0

    @property
    def battery_w(self) -> float:
        return sum(w for _, w in self._recent) / len(self._recent) if self._recent else 0.0

    @property
    def load_w(self) -> float:
        return max(0.0, self.battery_w - self.own_w)
