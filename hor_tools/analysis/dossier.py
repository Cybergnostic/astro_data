"""Optional versioned factual natal dossier for reasoning workflows."""
from __future__ import annotations

import json
from dataclasses import asdict, replace
from datetime import date, datetime
from importlib.metadata import PackageNotFoundError, version
from itertools import combinations

import swisseph as swe

from .. import astro_engine
from ..models import ChartInput, ChartRelationships, Houses, PlanetPosition, PlanetReport
from .aspects import ASPECTS, OUT_OF_SIGN_MAX_ORB, PLANET_ORBS, SIGN_ASPECT_ANGLES
from .contact_timeline import NAMES, scan_contact_timeline
from .dignity import SIGN_RULERS, sign_index_from_longitude
from .duads import dodekatemorion_longitude
from .technical import NatalTechnicalReport


def _distance(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def _pair(a: str, b: str) -> str:
    return "/".join(sorted((a, b)))


def _version() -> str:
    try:
        return version("hor-tools")
    except PackageNotFoundError:
        return "source-tree"


def build_role_map(planets, houses, reports) -> dict:
    """Complete candidate inventory; no qualitative final selection."""
    l1 = SIGN_RULERS[sign_index_from_longitude(houses.asc)]
    house_one = sorted(
        ({"planet": p.name, "asc_distance_deg": _distance(p.longitude, houses.asc)}
         for p in planets if p.house == 1),
        key=lambda row: (row["asc_distance_deg"], row["planet"]),
    )
    contacts = []
    for r in reports:
        if r.planet.name not in ("Moon", "Mercury"):
            continue
        for a in r.aspects:
            contacts.append({
                "receiver": r.planet.name, "candidate": a.other,
                "pair_id": _pair(r.planet.name, a.other), **asdict(a),
            })
    contacts.sort(key=lambda x: (x["orb"], x["receiver"], x["candidate"]))
    conjunctions = [c for c in contacts if c["kind"] == "conjunction"]
    rays = [c for c in contacts if c["kind"] != "conjunction"]
    tier = "house_one" if house_one else "conjunction" if conjunctions else "aspect" if rays else "none"
    # Preserve all occupants and competing rays even where lower-tier.
    return {
        "ascendant_ruler": l1,
        "house_one": house_one,
        "conjunction_candidates": conjunctions,
        "aspect_candidates": rays,
        "highest_eligible_tier": tier,
        "duad_asc_distances": [
            {"planet": p.name, "distance_deg": _distance(dodekatemorion_longitude(p.longitude), houses.asc)}
            for p in planets
        ],
    }


def build_pair_inventory(planets, reports) -> list[dict]:
    by_name = {r.planet.name: r for r in reports}
    pairs = []
    for a, b in combinations(planets, 2):
        sign_distance = (int(b.longitude % 360 // 30) - int(a.longitude % 360 // 30)) % 12
        sign_angle = SIGN_ASPECT_ANGLES.get(sign_distance)
        regard = "aversion" if sign_angle is None else "co_presence" if sign_angle == 0 else ASPECTS[sign_angle]
        sep = _distance(a.longitude, b.longitude)
        angle = min(ASPECTS, key=lambda x: abs(sep - x))
        pairs.append({
            "id": _pair(a.name, b.name), "bodies": [a.name, b.name],
            "sign_relation": regard, "sign_distance_a_to_b": sign_distance,
            "separation_deg": sep, "nearest_aspect": ASPECTS[angle],
            "nearest_residual_deg": abs(sep - angle),
            "sign_aspect_residual_deg": abs(sep - sign_angle) if sign_angle is not None else None,
            "ordinary_max_orb_deg": max(PLANET_ORBS[a.name], PLANET_ORBS[b.name]),
            "current_contacts": {
                a.name: [asdict(x) for x in by_name[a.name].aspects if x.other == b.name],
                b.name: [asdict(x) for x in by_name[b.name].aspects if x.other == a.name],
            },
        })
    return pairs


def build_dynamic_candidates(timeline: dict, planets, reports, l1: str) -> dict:
    """Use observed temporal order, not closest current angular residual.

    Chronological paths are descriptive candidates, not declarations that
    formal light transfer/collection is valid under every doctrine.
    """
    speeds = {p.name: abs(p.speed_long) for p in planets}
    by_name = {r.planet.name: r for r in reports}
    events = {e["id"]: e for e in timeline["events"]}
    sequences = timeline["sequences"]

    def endpoint(event, body):
        return next(n for n in event["bodies"] if n != body)

    def unique(name, direction):
        seq = sequences[name]
        ids = seq[direction + "_event_ids"]
        return events[ids[0]] if len(ids) == 1 and not seq["epoch_event_ids"] else None

    def edge(body, event):
        other = endpoint(event, body)
        aspect = next((a for a in by_name[body].aspects
                       if a.other == other and a.kind == event["aspect"]), None)
        return {"event_id": event["id"], "other": other, "aspect": event["aspect"],
                "epoch_contact": asdict(aspect) if aspect else None}

    translations = []
    for mover in NAMES:
        last, next_ = unique(mover, "last"), unique(mover, "next")
        if last is None or next_ is None:
            continue
        a, b = endpoint(last, mover), endpoint(next_, mover)
        if a == b:
            continue
        faster = speeds[mover] > max(speeds[a], speeds[b])
        e1, e2 = edge(mover, last), edge(mover, next_)
        current = e1["epoch_contact"], e2["epoch_contact"]
        strict_epoch = bool(faster and current[0] and current[1]
                            and not current[0]["applying"] and current[1]["applying"]
                            and not current[0]["self_applying"] and current[1]["self_applying"])
        translations.append({
            "id": "translation:" + last["id"] + ":" + next_["id"],
            "translator": mover, "from_planet": a, "to_planet": b,
            "last": e1, "next": e2, "faster_at_epoch": faster,
            "both_epoch_contacts": all(x is not None for x in current),
            "epoch_direction_and_speed_criteria": strict_epoch,
            "status": "ordered_candidate" if faster else "ordered_path_speed_criterion_not_met",
            "connects_l1": l1 in (a, b), "l1_is_mediator": l1 == mover,
            "ingress_ids_between": [
                e["id"] for e in timeline["ingresses"]
                if e["planet"] in (a, mover, b)
                and last["offset_seconds"] <= e["offset_seconds"] <= next_["offset_seconds"]
            ],
        })
    collections = []
    for collector in NAMES:
        feeders = []
        for name in NAMES:
            if name == collector:
                continue
            event = unique(name, "next")
            if event and endpoint(event, name) == collector:
                feeders.append((name, event))
        for (a, ea), (b, eb) in combinations(feeders, 2):
            slower = speeds[collector] < min(speeds[a], speeds[b])
            first, second = sorted((ea, eb), key=lambda e: (e["offset_seconds"], e["id"]))
            e1, e2 = edge(a, ea), edge(b, eb)
            current = e1["epoch_contact"], e2["epoch_contact"]
            collections.append({
                "id": "collection:" + first["id"] + ":" + second["id"],
                "collector": collector, "feeders": [a, b],
                "edges": [e1, e2], "collector_slower_at_epoch": slower,
                "epoch_direction_and_speed_criteria": bool(
                    slower and all(x and x["applying"] and x["self_applying"] for x in current)),
                "status": "ordered_candidate" if slower else "ordered_path_speed_criterion_not_met",
                "connects_l1": l1 in (a, b), "l1_is_collector": l1 == collector,
                "collector_other_events_before_second": [
                    e["id"] for e in timeline["events"]
                    if collector in e["bodies"] and 0 < e["offset_seconds"] <= second["offset_seconds"]
                    and e["id"] not in (ea["id"], eb["id"])
                ],
            })
    return {"translation_paths": translations, "collection_paths": collections}


def build_dossier(
    chart: ChartInput, planets: list[PlanetPosition], houses: Houses,
    reports: list[PlanetReport], relationships: ChartRelationships,
    technical: NatalTechnicalReport,
    *, half_window_hours: float = 48.0,
) -> dict:
    timeline = scan_contact_timeline(
        chart.datetime_utc,
        lambda dt: astro_engine.compute_motion_snapshot(replace(chart, datetime_utc=dt)),
        half_window_hours=half_window_hours,
    )
    roles = build_role_map(planets, houses, reports)
    l1 = roles["ascendant_ruler"]
    return {
        "schema_version": "0.1",
        "generator": {"package_version": _version(), "swiss_ephemeris_version": swe.version},
        "frame": {
            "epoch_utc": timeline["epoch_utc"], "jd_ut": astro_engine.julian_day_from_chart(chart),
            "latitude_deg": chart.latitude, "longitude_deg": chart.longitude,
            "utc_offset_hours": chart.tz_offset_hours,
            "zodiac": chart.zodiac, "house_system": chart.house_system,
            "sect": asdict(technical.solar),
        },
        "settings": {
            "planet_orbs_deg": dict(PLANET_ORBS), "out_of_sign_max_orb_deg": OUT_OF_SIGN_MAX_ORB,
            "orb_policy": "existing astro_data calculator; course variants not resolved",
            "duad_policy": "raw distances; legacy report may use 5 degrees",
        },
        "privacy": "No name or place label exported; birth epoch and coordinates can identify a chart.",
        "angles": asdict(houses),
        "planet_reports": [asdict(r) for r in reports],
        "house_roles": [asdict(h) for h in technical.houses],
        "role_inputs": roles,
        "pairs": build_pair_inventory(planets, reports),
        "static_relationships": asdict(relationships),
        "timeline": timeline,
        "dynamic_paths": build_dynamic_candidates(timeline, planets, reports, l1),
        "profile_inputs": {
            "motivation": asdict(technical.primary_motivation),
            "almuten_figuris": asdict(technical.almuten),
            "temperament": asdict(technical.temperament),
            "mind": asdict(technical.mind),
            "duads": [asdict(d) for d in technical.duads],
            "lots": asdict(technical.lots), "syzygy_longitude": technical.syzygy_longitude,
        },
        "warnings": [
            "Chronology is sampled and bounded; no exhaustive coverage claim.",
            "Static and chronological candidates may disagree; no universal doctrine is imposed.",
            "No final ruler of behaviour is selected by this dossier.",
        ],
    }


def dossier_json(dossier: dict) -> str:
    def serialize(value):
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, set):
            return sorted(value)
        raise TypeError(f"Unsupported dossier value: {type(value).__name__}")

    return json.dumps(dossier, ensure_ascii=False, indent=2, allow_nan=False, default=serialize) + "\n"


def chronology_text(dossier: dict) -> str:
    """Compact human-readable summary independent of console table widths."""
    timeline = dossier["timeline"]
    events = {e["id"]: e for e in timeline["events"]}

    def describe(ids):
        return "; ".join(
            f'{"/".join(events[i]["bodies"])} {events[i]["aspect"]} at {events[i]["utc"]}'
            for i in ids
        ) or "not found in window"

    lines = ["Chronological contact evidence (bounded sampled scan)",
             f'Window: {" to ".join(timeline["window_utc"])}',
             "Not a formal light-perfection verdict; see dossier JSON for criteria and limitations."]
    for name, seq in timeline["sequences"].items():
        lines.append(f'{name}: last {describe(seq["last_event_ids"])}; next {describe(seq["next_event_ids"])}')
        if seq["epoch_event_ids"]:
            lines.append(f'  epoch: {describe(seq["epoch_event_ids"])}')
    for p in dossier["dynamic_paths"]["translation_paths"]:
        lines.append(f'Translation path: {p["from_planet"]} -> {p["translator"]} -> {p["to_planet"]}; '
                     f'{p["last"]["aspect"]} then {p["next"]["aspect"]}; {p["status"]}; '
                     f'epoch direction/speed criteria: {p["epoch_direction_and_speed_criteria"]}; '
                     f'L1 endpoint: {p["connects_l1"]}')
    for p in dossier["dynamic_paths"]["collection_paths"]:
        lines.append(f'Collection path: {" & ".join(p["feeders"])} -> {p["collector"]}; '
                     f'{p["status"]}; epoch direction/speed criteria: '
                     f'{p["epoch_direction_and_speed_criteria"]}')
    return "\n".join(lines)
