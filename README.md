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

## Live data source

The collector uses Formula 1's current public SignalR Core endpoint. The legacy
`/signalr` negotiation endpoint returns `401`, but `/signalrcore` exposes public
timing, classification, session, weather, tyre, and race-control topics without
an account.

Car telemetry and GPS/track coordinates are not part of the anonymous public
topic set, so the map is parked. The dashboard never presents synthetic timing
or coordinates as live data.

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
session/meeting names, driver counts, and all six required topics.

## Repeatable end-to-end test

Run `./scripts/start-test.sh` to replay the newest non-empty local recording.
The same collector, normalizer, delay buffer, API, and dashboard paths are used,
so the test exercises the product without depending on an active F1 session.

Replay mode is clearly marked `LOCAL REPLAY`. Race-day mode is marked
`F1 API LIVE`; neither mode can silently fall back to demo drivers.
