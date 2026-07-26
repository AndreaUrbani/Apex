# Contributing to Apex Live

Thanks for helping improve Apex Live. The project values evidence-backed race
timing behavior, explicit failure states, and changes that keep the collector
usable on an ordinary local machine.

## Set up the project

Requirements:

- macOS, Linux, or Windows through WSL
- Python 3.12 or newer
- Node.js 22.13 or newer
- pnpm 11

```bash
./scripts/setup.sh --check
```

The self-contained demo does not require a live Formula 1 session:

```bash
./scripts/start-demo.sh
```

## Before opening a pull request

Run the complete local checks:

```bash
make check
```

Keep pull requests focused and explain which live packet, replay, diagnostic
event, or test demonstrates the behavior being changed.

Before a public release, run:

```bash
make release-check
```

## Data and privacy

Do not commit:

- race recordings or diagnostic reports;
- generated SQLite databases or cache files;
- credentials, cookies, connection tokens, or private API responses;
- copyrighted broadcast video or audio.

Use synthetic fixtures in tests. Team Radio URLs and live timing fields must
remain attributed to their upstream source.

## Scope

Apex Live intentionally displays Grand Prix races only. Practice, qualifying,
and sprint support should be proposed separately and must not weaken the
race-only parser boundary.
