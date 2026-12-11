from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from hor_tools.analysis.contact_timeline import NAMES, scan_contact_timeline
from hor_tools.analysis.dossier import build_dynamic_candidates, build_pair_inventory, build_role_map, dossier_json
from hor_tools.models import AspectInfo, Houses, PlanetPosition
from hor_tools.output import _light_paths_text

EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


def fake_sampler(dt):
    h = (dt - EPOCH).total_seconds() / 3600
    data = {name: (lon, 0., 4) for name, lon in zip(NAMES, (170, 0, 20, 100, 140, 70, 358), strict=True)}
    data["Moon"] = ((h % 360), 24., 4)
    data["Venus"] = (62., 0., 4)
    return data


def test_scan_wrap_and_order():
    t = scan_contact_timeline(EPOCH, fake_sampler, half_window_hours=3, step_minutes=30)
    index = {e["id"]: e for e in t["events"]}
    seq = t["sequences"]["Moon"]
    assert len(seq["last_event_ids"]) == len(seq["next_event_ids"]) == 1
    a, b = index[seq["last_event_ids"][0]], index[seq["next_event_ids"][0]]
    assert a["bodies"] == ["Moon", "Saturn"] and a["aspect"] == "conjunction"
    assert a["offset_seconds"] == pytest.approx(-7200, abs=.3)
    assert b["bodies"] == ["Moon", "Venus"] and b["aspect"] == "sextile"
    assert b["offset_seconds"] == pytest.approx(7200, abs=.3)
    assert len(t["events"]) == len({e["id"] for e in t["events"]})
    assert any(e["planet"] == "Moon" and e["boundary_deg"] == 0 for e in t["ingresses"])


def test_reversal_inside_step_finds_two_contacts():
    def sampler(dt):
        h = (dt - EPOCH).total_seconds() / 3600
        data = fake_sampler(EPOCH)
        data["Mercury"] = (50 + (h - .25)**2 - .01, 48 * (h - .25), 4)
        data["Mars"] = (50, 0, 4)
        return data
    t = scan_contact_timeline(EPOCH, sampler, half_window_hours=1, step_minutes=30)
    roots = [e for e in t["events"] if e["bodies"] == ["Mercury", "Mars"] and e["aspect"] == "conjunction"]
    assert [e["offset_seconds"] for e in roots] == pytest.approx([540, 1260], abs=.3)
    assert any(e["planet"] == "Mercury" for e in t["stations"])


def test_missing_window_and_exact_epoch_not_forced():
    t = scan_contact_timeline(EPOCH, fake_sampler, half_window_hours=.5)
    assert t["sequences"]["Moon"]["last_status"] == "not_found_in_window"
    assert t["coverage"] == "bounded_sampled_not_exhaustive"


def test_all_behavior_candidates_and_sign_geometry():
    planets = [PlanetPosition(n, lon, 0., 1., 0., house, False) for n, lon, house in
               (("Moon", 10., 1), ("Saturn", 15., 1), ("Mercury", 59., 2), ("Jupiter", 89., 3))]
    reports = [SimpleNamespace(planet=p, aspects=[]) for p in planets]
    reports[0].aspects = [AspectInfo("Saturn", "conjunction", 5, False, False)]
    roles = build_role_map(planets, Houses([], 0., 90.), reports)
    assert [x["planet"] for x in roles["house_one"]] == ["Moon", "Saturn"]
    assert len(roles["conjunction_candidates"]) == 1
    pairs = {p["id"]: p for p in build_pair_inventory(planets, reports)}
    assert pairs["Jupiter/Mercury"]["sign_relation"] == "aversion"
    assert pairs["Jupiter/Mercury"]["nearest_residual_deg"] == 30
    assert "house_one" in dossier_json(roles)


def test_dynamic_path_and_lossless_static_text():
    t = scan_contact_timeline(EPOCH, fake_sampler, half_window_hours=3)
    planets = [PlanetPosition(n, lon, 0., speed, 0., 1, False)
               for n, (lon, speed, _) in fake_sampler(EPOCH).items()]
    reports = [SimpleNamespace(planet=p, aspects=[]) for p in planets]
    moon = next(r for r in reports if r.planet.name == "Moon")
    moon.aspects = [AspectInfo("Saturn", "conjunction", 2, False, False),
                    AspectInfo("Venus", "sextile", 2, True, False, self_applying=True)]
    paths = build_dynamic_candidates(t, planets, reports, "Venus")["translation_paths"]
    path = next(p for p in paths if p["translator"] == "Moon")
    assert path["connects_l1"] and path["epoch_direction_and_speed_criteria"]
    assert (path["from_planet"], path["to_planet"]) == ("Saturn", "Venus")
    static = SimpleNamespace(translations=[SimpleNamespace(
        from_planet="Saturn", translator="Moon", to_planet="Venus",
        aspect_from=moon.aspects[0], aspect_to=moon.aspects[1])], collections=[])
    assert "conjunction with Saturn; sextile with Venus" in _light_paths_text(static)


def test_sampled_ephemeris_returns_actual_root_residual(monkeypatch, tmp_path):
    from hor_tools import astro_engine
    from hor_tools.models import ChartInput
    from dataclasses import replace
    monkeypatch.setattr(astro_engine, "EPHE_PATH", str(tmp_path))
    chart = ChartInput("synthetic", EPOCH, 0, 0, 0, "W", "T")
    t = scan_contact_timeline(EPOCH, lambda dt: astro_engine.compute_motion_snapshot(
        replace(chart, datetime_utc=dt)), half_window_hours=48)
    assert t["events"]
    assert max(e["residual_deg"] for e in t["events"]) < .001
    assert t["ephemeris_return_flags"]


def test_complete_dossier_export(monkeypatch, tmp_path):
    import json
    from pathlib import Path
    from hor_tools import astro_engine
    from hor_tools.cli import _render_report
    from hor_tools.hor_parser import load_hor

    monkeypatch.setattr(astro_engine, "EPHE_PATH", str(tmp_path))
    chart = load_hor(Path(__file__).parent / "fixtures" / "sample_nis.hor")
    md = tmp_path / "chart.md"
    html = tmp_path / "chart.html"
    output = tmp_path / "dossier.json"
    _render_report(chart, html, md, verbose_terminal=False, dossier_path=output,
                   dossier_hours=48)
    data = json.loads(output.read_text())
    assert len(data["pairs"]) == 21
    assert len(data["planet_reports"]) == 7
    assert len(data["house_roles"]) == 12
    assert "name" not in data["frame"]
    assert "Chronological contact evidence" in md.read_text()
    assert "Chronological contact evidence" in html.read_text()
    assert data["timeline"]["events"]
    assert "primary" not in data["role_inputs"]
