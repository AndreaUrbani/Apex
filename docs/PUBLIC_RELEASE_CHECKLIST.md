# Public release checklist

Use this checklist before the first public GitHub push.

## Local verification

- [ ] `./scripts/setup.sh --check` succeeds from a fresh clone.
- [ ] `./scripts/check-public-release.sh --audit` passes.
- [ ] `git status --ignored` shows recordings, diagnostics, caches, `.env`, and
      SQLite files as ignored.
- [ ] `./scripts/start-demo.sh` works without a `recordings/` directory.
- [ ] `./scripts/check-live-source.py` is treated as optional and may fail when
      the upstream endpoint changes.
- [ ] No private diagnostic JSON or race recording has been copied into docs,
      issues, or screenshots.

## GitHub repository

- [ ] Use `main` as the default branch.
- [ ] Add the public description and recommended topics from
      [LAUNCH_GUIDE.md](LAUNCH_GUIDE.md).
- [ ] Upload `public/apex-live-official-dashboard.png` as the repository social preview.
- [ ] Enable Dependabot alerts, secret scanning, push protection, and private
      vulnerability reporting.
- [ ] Protect the default branch and require the `Python 3.12` and
      `Node.js 22` CI jobs.
- [ ] Confirm that MIT is intended for the original code and review
      `THIRD_PARTY_NOTICES.md`.

## Release message

State clearly that Apex Live is:

- an unofficial fan project;
- local-first and experimental;
- dependent on an undocumented public timing endpoint;
- not a source of official FIA classification;
- shipped without recordings, credentials, or proprietary media.
