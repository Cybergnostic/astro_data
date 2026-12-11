# hor-tools

[![CI](https://github.com/Cybergnostic/astro_data/actions/workflows/ci.yml/badge.svg)](https://github.com/Cybergnostic/astro_data/actions/workflows/ci.yml)

`hor-tools` turns classic Morinus `.hor` files into a compact terminal snapshot and complete Traditional Astrology reports in Markdown and HTML.

It uses Sun through Saturn, the Tropical zodiac, Whole Sign houses, Swiss Ephemeris, and the project/course traditional rules. It is a **technical worksheet for the astrologer**, not an automatic natal-reading engine.

![hor-tools HTML report](docs/img/report_example.png)

*Fictional example chart; the screenshot shows the current HTML report layout.*

## Quick start

Requirements: Python 3.11+, [`uv`](https://docs.astral.sh/uv/), and Swiss Ephemeris files.

```bash
uv sync --all-groups
export SWISSEPH_EPHE=~/.local/share/swisseph

uv run hor-reader chart.hor
```

The normal command prints the compact terminal view and automatically creates:

```text
outputs/chart_report.md
```

Generate HTML too:

```bash
uv run hor-reader chart.hor --html chart.html
```

Simple output names are written under `outputs/`.

Useful options:

```bash
uv run hor-reader chart.hor --md custom.md
uv run hor-reader chart.hor --html chart.html --no-md
uv run hor-reader chart.hor --verbose-terminal
uv run hor-reader --help
```

## What it covers

- planetary positions, dignities, debilities, sect, Hayz/Halb, motion and synodic state
- traditional major aspects, application/separation, antiscia and related relationship doctrines
- reception, generosity and repulsion (`odbojnost`)
- fixed stars and lunar/planetary conditions
- duads / dodekatemoria
- Hermetic and supported topical Lots
- planetary day and hour
- temperament
- Primary Motivation factors
- Ruler of Behaviour
- Quality-of-Mind factors and Almuten of Mind
- Almuten Figuris

Where the source requires qualitative judgment, the program presents the factors instead of manufacturing a final interpretation.

## Example reports

- [Markdown report](outputs/jovan.md)
- [HTML report](outputs/jovan.html)

## Normalized report input

Integrations that already have validated birth data do not need to manufacture a
Morinus `.hor` file. The normalized report command feeds the same report engine:

```bash
uv run hor-report \
  --name "Client" \
  --date 1988-06-08 \
  --time 19:20 \
  --tz Europe/Belgrade \
  --lat 43.316667 \
  --lon 21.9 \
  --location "Nish, Yugoslavia" \
  --sex unknown \
  --md outputs/hint_users/client_report.md \
  --html outputs/hint_users/client_report.html
```

The command uses the same Traditional Astrology calculations and renderers as
`hor-reader`; only the input adapter differs.

## Other commands

```bash
uv run hor-scan-events --help
uv run hor-scan-asc --help
uv run hor-report --help
```

`hor-scan-events` scans ingresses and exact aspects. `hor-scan-asc` scans Ascendant-sign windows and supports IANA timezones for DST-aware ranges.

## Development

```bash
uv run ruff check hor_tools tests scan_events.py asc_window_scan.py
uv run pytest -q
uv build
```

CI runs lint, tests, package builds, clean-wheel imports, and CLI smoke tests.

## Documentation

See [`context.md`](context.md) for the architecture, calculation boundaries, parser details, source-specific rules, and maintainer notes.

## Optional expert-reasoning dossier (v0.1)

Both input adapters support `--dossier PATH` and `--dossier-hours 48`
(hours on each side of chart epoch; default 48). Example:

```bash
uv run hor-reader chart.hor --dossier chart_dossier.json
```

This writes versioned JSON with exact chart positions, roles, all 21 classical
pairs, full behaviour candidate inventory, existing condition worksheets,
static relationships, sampled actual aspect/ingress/station chronology and
ordered translation/collection candidates. The Markdown/HTML report includes
a concise chronology summary when requested, and a separate lossless list
of static light paths regardless of terminal width.

The scanner refines aspect roots using actual signed ephemeris motion,
including observed relative-speed reversals. It is bounded and sampled,
not proof of exhaustive contacts; missing events and epoch ties are explicit.
A chronological path is not an automatic doctrinal perfection or final
significator. Legacy static calculations and default orb settings are unchanged.
The dossier omits name/place labels but retains birth epoch and coordinates:
treat it as private chart data. No new psychological or predictive scoring.
