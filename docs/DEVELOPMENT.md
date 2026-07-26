# Development guide

This guide covers local setup and repository maintenance. For race-day
operation, use [GUIDA_OPERATIVA.md](GUIDA_OPERATIVA.md).

## Automated setup

Requirements:

- macOS, Linux, or Windows through WSL;
- Python 3.12 or newer;
- Node.js 22.13 or newer;
- pnpm 11, either installed directly or available through Corepack.

Run:

```bash
./scripts/setup.sh
```

The script:

1. verifies the Python and Node.js versions;
2. reuses a compatible `.venv`, or finds Python 3.12+ and creates it;
3. installs pinned Python development dependencies;
4. installs the exact frontend dependency graph from `pnpm-lock.yaml`.

Use `./scripts/setup.sh --runtime-only` to omit pytest, or
`./scripts/setup.sh --check` to install and immediately run the complete test
suite. If a compatible Python has a custom executable name or location, run
`APEX_PYTHON=/path/to/python ./scripts/setup.sh`.

## Common commands

| Command | Purpose |
| --- | --- |
| `make setup` | Install the project |
| `make demo` | Run the self-contained synthetic race |
| `make preflight` | Test the public live source |
| `make live` | Start the live collector and dashboard |
| `make check` | Run Python tests, lint, build, and frontend tests |
| `make sync-db` | Synchronize the historical SQLite database |
| `make release-check` | Run tests, secret/file checks, and npm audit |

The underlying scripts can always be called directly when `make` is not
available.

## Configuration

All settings have safe defaults. Copy `.env.example` to `.env` only when a
local override is required.

Environment variables use the `APEX_` prefix.

| Variable | Default | Meaning |
| --- | --- | --- |
| `APEX_DEFAULT_DELAY_SECONDS` | `30` | Initial backend delay setting |
| `APEX_BUFFER_SECONDS` | `300` | Snapshot retention |
| `APEX_STALE_WARNING_SECONDS` | `25` | Feed warning threshold |
| `APEX_STALE_CRITICAL_SECONDS` | `60` | Feed reconnect threshold |
| `APEX_ENABLE_CONTEXT_HISTORY` | `true` | Load circuit context from Jolpica |
| `APEX_ENABLE_HISTORY_DATABASE` | `true` | Synchronize local SQLite history |
| `APEX_HISTORY_DATABASE_START_YEAR` | `2000` | Default statistics lower bound |
| `APEX_FINAL_SNAPSHOT_PATH` | `.cache/last-completed-race.json` | Latest completed Grand Prix cache |

Demo and replay scripts set their own temporary environment values. They do not
modify `.env`.

## Testing strategy

The Python tests cover:

- partial packet merging;
- race-only session isolation;
- race phases and driver notices;
- delay-buffer spoiler safety;
- source watchdog behavior;
- Team Radio URL construction;
- championship baselines;
- historical SQLite import and statistics;
- the complete synthetic demo timeline.

The frontend test builds the application before checking the server-rendered
shell. GitHub Actions runs Python and frontend jobs independently.

No automated test depends on the Formula 1 or Jolpica network services.

## Generated and private files

Never commit:

- `.env`;
- `recordings/`;
- `diagnostics/`;
- `.cache/`, including `last-completed-race.json`;
- `data/*.sqlite*`;
- build output or dependency directories.

Run `./scripts/check-public-release.sh` before committing and add `--audit`
before a public release.

## Dependency updates

Keep exact versions in `requirements.txt` and `requirements-dev.txt`. Use pnpm
for frontend changes and commit the updated `pnpm-lock.yaml`.

After any dependency update:

```bash
make check
pnpm audit --prod
```

Dependabot is configured for Python, npm, and GitHub Actions.
