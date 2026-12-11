"""Bounded, ephemeris-sampled chronological contact evidence.

This is astronomical evidence, not a verdict on natal or horary perfection.
The scan splits intervals at observed relative-speed reversals. It does not
claim mathematically exhaustive coverage between samples.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import lru_cache
from itertools import combinations
from math import ceil, floor, isfinite
from typing import Callable

from .aspects import ASPECTS

NAMES = ("Sun", "Moon", "Mercury", "Venus", "Mars", "Jupiter", "Saturn")
# (longitude in degrees, signed longitudinal speed in deg/day, backend flags)
Snapshot = dict[str, tuple[float, float, int]]
Sampler = Callable[[datetime], Snapshot]


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _near(angle: float, reference: float) -> float:
    return reference + (angle - reference + 180.0) % 360.0 - 180.0


def _root(fn, left: float, right: float, tolerance: float) -> float:
    """Bisect a bracket in seconds; retain exact endpoints."""
    fl, fr = fn(left), fn(right)
    if abs(fl) <= 1e-10:
        return left
    if abs(fr) <= 1e-10:
        return right
    if fl * fr > 0:
        raise ValueError("root not bracketed")
    while right - left > tolerance:
        mid = (left + right) / 2.0
        fm = fn(mid)
        if abs(fm) <= 1e-10:
            return mid
        if fl * fm <= 0:
            right = mid
        else:
            left, fl = mid, fm
    return (left + right) / 2.0


def scan_contact_timeline(
    epoch: datetime,
    sample: Sampler,
    *,
    half_window_hours: float = 48.0,
    step_minutes: float = 30.0,
    tolerance_seconds: float = 0.25,
) -> dict:
    """Return ordered exact-contact candidates, ingresses and stations.

    Times are refined against actual ephemeris positions, not extrapolated from
    epoch speed. A relative-speed sign change splits an interval to detect two
    crossings around an extremum. Unobserved multiple reversals and exact
    tangencies remain limitations of bounded sampling.
    """
    if not all(isfinite(x) and x > 0 for x in (half_window_hours, step_minutes, tolerance_seconds)):
        raise ValueError("scan window, step and tolerance must be finite and positive")
    if half_window_hours > 24 * 31 or step_minutes > 60 or tolerance_seconds >= step_minutes * 60:
        raise ValueError("window <= 31 days per side, step <= 60 min, tolerance < step required")
    count = ceil(half_window_hours * 60 / step_minutes)
    if count > 10000:
        raise ValueError("scan sample limit exceeded")
    epoch = _utc(epoch)
    end = half_window_hours * 3600
    step = end / count
    grid = [i * step for i in range(-count, count + 1)]
    backend_flags: set[int] = set()

    @lru_cache(maxsize=32768)
    def at(seconds: float) -> Snapshot:
        data = sample(epoch + timedelta(seconds=seconds))
        if set(data) != set(NAMES):
            raise ValueError("snapshot must contain the seven classical planets")
        for lon, speed, flags in data.values():
            if not isfinite(lon) or not isfinite(speed):
                raise ValueError("non-finite ephemeris result")
            backend_flags.add(flags)
        return data

    def stamp(seconds: float) -> str:
        return (epoch + timedelta(seconds=seconds)).isoformat()

    events: list[dict] = []
    ingresses: list[dict] = []
    stations: list[dict] = []
    last_seen: dict[tuple, float] = {}

    def emit(target: list[dict], key: tuple, t: float, **fields) -> None:
        prev = last_seen.get(key)
        if prev is not None and abs(t - prev) <= tolerance_seconds:
            return
        last_seen[key] = t
        event_id = ":".join(str(x) for x in key) + ":" + stamp(t)
        target.append(dict(id=event_id, utc=stamp(t), offset_seconds=t, **fields))

    branches = sorted(
        (branch, kind, angle)
        for angle, kind in ASPECTS.items()
        for branch in {angle % 360.0, (-angle) % 360.0}
    )

    def split(left, right, velocity):
        vl, vr = velocity(left), velocity(right)
        if vl * vr < 0:
            turning = _root(velocity, left, right, tolerance_seconds / 4)
            if left < turning < right:
                return (left, turning, right)
        return (left, right)

    for left, right in zip(grid, grid[1:], strict=False):
        before, after = at(left), at(right)
        for name in NAMES:
            def velocity(t, name=name):
                return at(t)[name][1]

            cuts = split(left, right, velocity)
            if len(cuts) == 3:
                turning = cuts[1]
                emit(stations, ("station", name), turning, planet=name,
                     direction_after="direct" if after[name][1] > 0 else "retrograde")
            elif abs(after[name][1]) <= 1e-10 and abs(before[name][1]) > 1e-10:
                emit(stations, ("station_sample", name), right, planet=name,
                     direction_after=None)
            for lo, hi in zip(cuts, cuts[1:], strict=False):
                anchor = at(lo)[name][0]

                def phase(t, name=name, anchor=anchor):
                    return _near(at(t)[name][0], anchor)

                start, finish = phase(lo), phase(hi)
                if abs(start - finish) <= 1e-10:
                    continue
                low, high = sorted((start, finish))
                for index in range(ceil((low - 1e-10) / 30), floor((high + 1e-10) / 30) + 1):
                    boundary = index * 30.0
                    def fn(t, boundary=boundary, phase=phase):
                        return phase(t) - boundary
                    if fn(lo) * fn(hi) > 0 and min(abs(fn(lo)), abs(fn(hi))) > 1e-10:
                        continue
                    t = _root(fn, lo, hi, tolerance_seconds)
                    direction = "direct" if finish > start else "retrograde"
                    emit(ingresses, ("ingress", name, index % 12, direction), t,
                         planet=name, boundary_deg=boundary % 360, direction=direction,
                         entered_sign_index=(index if direction == "direct" else index - 1) % 12,
                         residual_deg=abs(fn(t)))
        for a, b in combinations(NAMES, 2):
            def rel_speed(t, a=a, b=b):
                return at(t)[b][1] - at(t)[a][1]

            cuts = split(left, right, rel_speed)
            for lo, hi in zip(cuts, cuts[1:], strict=False):
                anchor = (at(lo)[b][0] - at(lo)[a][0]) % 360

                def phase(t, a=a, b=b, anchor=anchor):
                    snap = at(t)
                    return _near(snap[b][0] - snap[a][0], anchor)

                start, finish = phase(lo), phase(hi)
                if abs(start - finish) <= 1e-10:
                    continue
                low, high = sorted((start, finish))
                for branch, kind, angle in branches:
                    for turn in range(ceil((low - branch - 1e-10) / 360),
                                      floor((high - branch + 1e-10) / 360) + 1):
                        target = branch + turn * 360
                        def fn(t, target=target, phase=phase):
                            return phase(t) - target
                        if fn(lo) * fn(hi) > 0 and min(abs(fn(lo)), abs(fn(hi))) > 1e-10:
                            continue
                        t = _root(fn, lo, hi, tolerance_seconds)
                        snap = at(t)
                        emit(events, ("aspect", a, b, branch), t, bodies=[a, b],
                             aspect=kind, aspect_deg=angle, branch_deg=branch,
                             residual_deg=abs(fn(t)), relative_speed_deg_day=rel_speed(t),
                             longitudes_deg={n: snap[n][0] for n in (a, b)},
                             signs={n: int(snap[n][0] % 360 // 30) for n in (a, b)},
                             bracket_utc=[stamp(lo), stamp(hi)])

    for records in (events, ingresses, stations):
        records.sort(key=lambda e: (e["offset_seconds"], e["id"]))

    sequences = {}
    for name in NAMES:
        own = [e for e in events if name in e["bodies"]]
        past = [e for e in own if e["offset_seconds"] < -tolerance_seconds]
        future = [e for e in own if e["offset_seconds"] > tolerance_seconds]
        current = [e["id"] for e in own if abs(e["offset_seconds"]) <= tolerance_seconds]
        last = [e["id"] for e in past
                if past[-1]["offset_seconds"] - e["offset_seconds"] <= tolerance_seconds]
        next_ = [e["id"] for e in future
                 if e["offset_seconds"] - future[0]["offset_seconds"] <= tolerance_seconds]
        sequences[name] = dict(last_event_ids=last, next_event_ids=next_,
                               epoch_event_ids=current,
                               last_status="found_in_scan" if last else "not_found_in_window",
                               next_status="found_in_scan" if next_ else "not_found_in_window")
    return {
        "epoch_utc": epoch.isoformat(),
        "window_utc": [stamp(-end), stamp(end)],
        "step_minutes": step / 60,
        "tolerance_seconds": tolerance_seconds,
        "ephemeris_return_flags": sorted(backend_flags),
        "coverage": "bounded_sampled_not_exhaustive",
        "limitations": [
            "Multiple speed reversals between samples or tangencies may be missed.",
            "No contact found in the window does not mean no contact exists.",
            "Exact epoch contacts and near-simultaneous ties are not forced into an order.",
        ],
        "events": events, "ingresses": ingresses, "stations": stations,
        "sequences": sequences,
    }
