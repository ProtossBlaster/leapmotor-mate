"""The car's battery: what a share of its pack holds.

Shared by the poller and the web, so it imports nothing: the web loads it from poller/ for the length
of one import, since the two directories share module names."""


def soc_kwh(points: float, capacity_kwh: float) -> float:
    """`points` of SoC, one reading or the difference of two, in kWh of a pack of `capacity_kwh`."""
    return points / 100.0 * capacity_kwh
