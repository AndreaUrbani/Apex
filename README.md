# Apex Live

A local-first Formula racing timing wall for the Hungarian Grand Prix. The
current MVP deliberately does one job: turn Formula 1's public live timing feed
into a readable leaderboard with gaps, lap times, tyres, pit state, all three
sectors, every public mini-sector, weather, and Race Control messages.

> Unofficial fan project. Not affiliated with Formula 1, the FIA, teams, broadcasters, or timing-data providers.

## Race-ready MVP

- Local SignalR Core collector
- Immutable compressed raw recorder
- Normalized leaderboard, gap, interval, last/best lap, tyres, pit stops
- Three sectors and the full 7 + 9 + 6 public mini-sector status bars
- Weather and Race Control
- FastAPI health, state, and WebSocket endpoints
- Real-data-only UI with explicit offline/waiting states
- Repeatable replay using the same parser and UI as race day
- Persistent race-day black box with stale-feed watchdog and downloadable report
- Verified 711-point Hungaroring centerline with all 14 turns
- Native `Position.z` decoder, 2 Hz quality gate, outlier rejection, and smooth dots

## Live data source

The collector uses Formula 1's current public SignalR Core endpoint. The legacy
`/signalr` negotiation endpoint returns `401`, but `/signalrcore` exposes public
timing, classification, session, weather, tyre, and race-control topics without
an account.

The collector requests `Position.z`, but the anonymous live initial snapshot
does not currently include it. The dashboard therefore treats live positions
as an optional verified channel: dots appear only at 2 Hz or better, with at
least ten valid cars, on circuit key 4, and within 35 metres of the verified
centerline. Stale, missing, malformed, or off-track coordinates hide the dots
and create a System Log event. Mini-sector progress is never used as a hidden
map fallback.

The local Hungaroring geometry contains 711 ordered points and was validated
against 300,836 real coordinates from the 2026 qualifying `Position.z` archive.
The measured moving-car distance from the centerline is 5.29 metres at p90.

The product and visual benchmark is
[`slowlydev/f1-dash`](https://github.com/slowlydev/f1-dash). Apex Live uses its
timing-wall clarity as inspiration while keeping an independent implementation
and collector.

## Local development

Requirements: Python 3.12+, Node.js 22+, and pnpm or npm.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
pnpm install
./scripts/start-local.sh
```

Dashboard: `http://localhost:3000`  
Local API: `http://127.0.0.1:8000/health`

Recordings are written under `recordings/` and excluded from Git.

## Race-day diagnostics

Every local run creates two private, Git-ignored diagnostic artifacts:

- `diagnostics/race-day-<timestamp>.ndjson`: append-only system event log
- `diagnostics/latest-report.json`: current shareable snapshot

The watchdog marks the feed as `warning` after 10 seconds without a timing
update and `critical` after 30 seconds. A later update records
`FEED_RECOVERED`, including the outage duration.

Use the **SYSTEM LOG** control in the dashboard to inspect recent events, open
the current JSON, or download `apex-live-diagnostic-report.json`. The report
contains no account credentials: it includes connection health, last update,
session, driver count, topic counters, recorder state, errors, and recent
system events.

Direct endpoints:

- `http://127.0.0.1:8000/diagnostics/report`
- `http://127.0.0.1:8000/diagnostics/download`

## Pre-race source test

This command negotiates a fresh anonymous SignalR Core connection, opens the
WebSocket, subscribes to every required topic, and validates the initial real
snapshot:

```bash
./scripts/check-live-source.py
```

A successful result has `"ok": true`, transport `signalrcore`, the latest
session/meeting names, driver counts, and all six required timing topics. It
also listens for eight seconds and reports whether `Position.z` or `CarData.z`
arrived live; absence does not invalidate the timing wall, but keeps map dots
hidden.

## Repeatable end-to-end test

Run `./scripts/start-test.sh` to replay the newest non-empty local recording.
The same collector, normalizer, delay buffer, API, and dashboard paths are used,
so the test exercises the product without depending on an active F1 session.

Replay mode is clearly marked `LOCAL REPLAY`. Race-day mode is marked
`F1 API LIVE`; neither mode can silently fall back to demo drivers.

The prepared `recordings/hungaroring-map-test.ndjson.gz` replay combines the
real timing recording with the matching official 2026 `Position.z` frames.
During that replay the map must show `GPS VERIFIED`, at least 10 cars, and a
sample rate above 2 Hz.

See [`docs/MAP_PIPELINE.md`](docs/MAP_PIPELINE.md) for geometry provenance,
quality gates, provider options, and the exact failure behavior.
