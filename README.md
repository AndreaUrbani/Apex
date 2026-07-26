# Apex Live

![Apex Live official timing wall](public/apex-live-official-dashboard.png)

_Concept preview. The running application labels synthetic, replayed, delayed,
stale, and live data explicitly._

A local-first, race-only Formula 1 timing wall built with Python, FastAPI,
React, and WebSockets.

Apex Live turns the public Formula 1 timing stream into a dense race console:
leaderboard, gaps, intervals, best and last laps, tyres, sectors,
mini-sectors, weather, Race Control, Team Radio, live championship projection,
and circuit-specific historical context.

The project is intentionally honest about its data. Demo, replay, delayed
display, stale feed, unavailable source, and live race are visibly different
states. It never presents synthetic timing as live data.

> **Project status:** experimental and suitable for local use, demos, and
> parser research. The live source is public and unauthenticated, but it is not
> a documented or supported Formula 1 developer API.

> **Disclaimer:** unofficial fan project. Not affiliated with or endorsed by
> Formula 1, the FIA, any team, broadcaster, or timing-data provider. Formula 1
> and related marks belong to their respective owners.

## Why this project is interesting

- One ingestion path powers live timing, recorded replay, and the synthetic
  demo.
- The parser accepts Grand Prix races only; practice, qualifying, and sprint
  timing cannot leak into the race wall.
- Every incoming packet can be recorded locally as compressed NDJSON for
  evidence-based debugging.
- A five-minute snapshot buffer applies one coherent custom delay to the whole
  dashboard.
- A watchdog distinguishes upstream silence from local failures and requests a
  reconnect during an active race.
- The completed Grand Prix is cached locally and remains on screen until the
  following race weekend actually starts.
- A portable SQLite database mirrors the full available Formula 1 history and
  exposes statistics without a scraper or API key.

## Download and run it on your computer

Yes: the complete project can be downloaded from GitHub and run locally.
Apex Live is not a hosted timing website. The Python backend and the frontend
start on the user's own computer, and the dashboard is private to that machine
by default.

Requirements:

- macOS, Linux, or Windows through WSL
- Python 3.12 or newer
- Node.js 22.13 or newer
- pnpm 11

### Option 1: download the ZIP

No Git knowledge is required:

1. Click the green **Code** button at the top of this repository.
2. Select **Download ZIP**.
3. Extract the downloaded archive.
4. Open Terminal (or WSL on Windows) inside the extracted folder.
5. Run:

```bash
bash ./scripts/setup.sh
bash ./scripts/start-demo.sh
```

### Option 2: clone with Git

```bash
git clone https://github.com/AndreaUrbani/Apex.git apex-live
cd apex-live

./scripts/setup.sh
./scripts/start-demo.sh
```

When the startup messages report that both services are ready, open a browser
on the same computer and enter `http://localhost:3000` in the address bar.
`localhost` always means “this computer”: it is not Andrea's machine and it
does not publish the dashboard on the internet.

`setup.sh` verifies the required tool versions, creates the Python virtual
environment, and installs the locked Python and frontend dependencies. Use
`./scripts/setup.sh --check` to install and validate the project in one pass.

The bundled demo works on a fresh clone and needs no race recording or live
Formula 1 session. It runs a deterministic synthetic ten-lap race with pit
stops, Safety Car, VSC, rain, red flag, penalties, fastest sectors, retirement,
and a final classification.

To build the same synthetic scenario with the roster from one of your private
recordings:

```bash
APEX_DEMO_SOURCE_RECORDING=/absolute/path/to/race.ndjson.gz \
  ./scripts/start-demo.sh
```

## Run the live collector

```bash
./scripts/check-live-source.py
./scripts/start-local.sh
```

The collector starts on `127.0.0.1:8000`; the frontend starts on
`localhost:3000`.

The preflight command verifies the current anonymous SignalR Core negotiation,
opens the WebSocket, subscribes to the required topics, and reports whether the
upstream session is actually a Race. Before Formula 1 publishes the Race,
`LOCKED_UNTIL_RACE` is an expected state.

Live mode records packets under `recordings/` and diagnostics under
`diagnostics/`. Both directories are private, generated locally, and excluded
from Git.

After the chequered flag, the latest complete classification is stored in
`.cache/last-completed-race.json`. Opening Apex Live again shows that frozen
Grand Prix result until the next weekend's FP1 starts. A fresh clone does not
ship official race data: it creates the cache when the current public feed
still exposes the completed Race.

## Core features

- leaderboard, gaps, intervals, best/last lap, laps, pit stops, and tyres;
- three sectors and every mini-sector status published for the circuit;
- track state, pit-lane state, weather, and Race Control;
- official upstream Team Radio audio when available, without transcription;
- per-driver operational tags for penalties, investigations, flags, pit state,
  retirements, fastest laps, and position changes;
- custom display delay from 0 to 300 seconds;
- provisional driver and constructor championship projections;
- automatic circuit selection and static reference geometry;
- circuit-specific historical patterns clearly labelled as correlations;
- downloadable race-day diagnostic report;
- deterministic replay through the same normalizer and UI as live mode;
- persistent `LAST GP FINAL` display across restarts, released when the next
  FP1 starts.

## Historical Formula 1 database

The Python backend creates `data/f1-history.sqlite` from the
[Jolpica F1 database dump](https://github.com/jolpica/jolpica-f1/blob/main/docs/database_dumps.md).
The generated file is excluded from Git.

The current local database contains 18 relational tables and the complete
available season range, 1950 onward. Statistics default to 2000 onward, and
callers can request `since=1950`.

```bash
./scripts/sync-f1-database.py
./scripts/sync-f1-database.py --force
```

The free public dump is delayed by 14 days. It is a durable historical layer,
not a substitute for the live race stream.

## Architecture

```text
Formula 1 public timing
          │
          ▼
SignalR Core source ─────────► compressed raw recorder
          │
          ▼
race-only normalizer
          │
          ├──────────────► circuit/history context
          │
          ▼
five-minute snapshot buffer
          │
          ▼
FastAPI + local WebSocket ───► React timing wall

Jolpica dump ────────────────► local SQLite statistics database
```

Timing ingestion never waits for the historical layer. A history API or
network failure therefore cannot freeze the race leaderboard.

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Local API

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Feed and historical database health |
| `GET /state?delay=0` | Current or delayed normalized snapshot |
| `WS /ws` | Live snapshot stream and delay control |
| `GET /diagnostics/report` | Current diagnostic JSON |
| `GET /diagnostics/download` | Downloadable diagnostic report |
| `GET /statistics/database` | Historical database coverage and source hash |
| `GET /statistics/current-circuit?since=2000` | Current circuit statistics |
| `GET /statistics/circuit/{reference}?since=2000` | Circuit statistics |
| `GET /statistics/driver/{reference}?since=2000` | Driver statistics |

## Development checks

Run everything CI runs:

```bash
make check
```

`pnpm test` builds the complete frontend before validating the rendered HTML.
The Python suite uses synthetic fixtures and does not require network access.
Before a public push, run `make release-check` to add secret, generated-file,
file-size, and dependency-advisory checks.

## Repository layout

```text
app/         React timing wall
collector/   source, parser, buffer, recorder, diagnostics, statistics
data/        licensed circuit catalog; generated SQLite is ignored
docs/        architecture, data catalog, limitations, race-day guides
scripts/     preflight, live, demo, replay, and synchronization commands
tests/       Python behavior tests and rendered frontend checks
worker/      vinext/Cloudflare build entry point
```

## Data, privacy, and responsible use

- No Formula 1 account, API key, paid API, or web scraper is required.
- Connection tokens are ephemeral and are never written to source files.
- Recordings, diagnostics, caches, databases, and `.env` files are ignored.
- Do not publish raw recordings or Team Radio files without confirming that
  you have the right to redistribute them.
- Respect upstream service limits and expect the undocumented live endpoint to
  change or become unavailable.
- This software is provided without any guarantee of timing accuracy. Official
  FIA classification remains authoritative.

The circuit catalog is sourced from
[`bacinger/f1-circuits`](https://github.com/bacinger/f1-circuits) under MIT;
see [data/CIRCUIT_DATA_LICENSE.md](data/CIRCUIT_DATA_LICENSE.md).

Historical data supplied by Jolpica is subject to its separate
`CC BY-NC-SA 4.0` data terms. Formula 1 live timing, race data, Team Radio, and
marks are not licensed under Apex Live's MIT License. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) before enabling live or
historical integrations.

## Known limitations

- The live endpoint has no published compatibility contract.
- Live car GPS/telemetry is not treated as available; the map is a static
  reference and never shows invented live dots.
- Team Radio contains audio paths but no transcript.
- Championship projections are provisional and do not replace final FIA
  penalties, countback, or classification changes.
- The frontend is designed to accompany a backend running on the same machine;
  a static public frontend deployment is not a hosted timing service.

See [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) and
[docs/DATA_CATALOG.md](docs/DATA_CATALOG.md).

## Documentation

- [Development and automated setup](docs/DEVELOPMENT.md)
- [GitHub and LinkedIn launch guide](docs/LAUNCH_GUIDE.md)
- [Operational guide (Italian)](docs/GUIDA_OPERATIVA.md)
- [Race-day runbook](docs/RACE_DAY_RUNBOOK.md)
- [Race state model](docs/RACE_STATE_MODEL.md)
- [Formula 1 data catalog](docs/DATA_CATALOG.md)
- [Project plan](docs/PROJECT_PLAN.md)
- [Changelog](CHANGELOG.md)

## Contributing and security

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) before
opening a pull request. Report vulnerabilities according to
[SECURITY.md](SECURITY.md), never in a public issue.

The original Apex Live source code and synthetic demo are released under the
[MIT License](LICENSE). Third-party data and marks remain subject to their own
terms, documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
