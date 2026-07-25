# Apex Live

A local-first, spoiler-safe Formula racing dashboard. It records the live timing feed immediately, normalizes the useful race state, and applies one shared broadcast delay before anything is shown.

> Unofficial fan project. Not affiliated with Formula 1, the FIA, teams, broadcasters, or timing-data providers.

## MVP status

- Local SignalR Core collector
- Immutable compressed raw recorder
- Normalized session, lap, driver timing, track status, and race-control state
- Five-minute in-memory delay buffer
- FastAPI health, state, and WebSocket endpoints
- Technical dashboard with automatic demo fallback
- Broadcast Sync controls from 0–120 seconds

## Live data source

The collector uses Formula 1's current public SignalR Core endpoint. The legacy
`/signalr` negotiation endpoint returns `401`, but `/signalrcore` exposes public
timing, classification, session, weather, tyre, and race-control topics without
an account.

Car telemetry and GPS/track coordinates are not part of the anonymous public
topic set. The dashboard must not present synthetic coordinates as live data.
Static Formula 1 session archives remain useful for parser and replay tests.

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

## Repeatable test

Run `./scripts/start-test.sh` to replay the newest non-empty local recording.
The same collector, normalizer, delay buffer, API, and dashboard paths are used,
so the test exercises the product without depending on an active F1 session.

Use **VAI LIVE** to inspect the immediate replay. Set a delay and verify that
the dashboard first shows **BUILDING SPOILER-SAFE BUFFER**, then switches all
timing widgets together once enough history is available.

## Safety rule

The recorder always receives the immediate live feed. Broadcast delay only affects playback. Track position, classification, tyres, race control, flags, and telemetry must all use the same playback clock so the dashboard cannot reveal an event early.
