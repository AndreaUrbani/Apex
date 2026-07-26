# Changelog

All notable changes to Apex Live will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- anonymous SignalR Core live timing collector;
- race-only parser and explicit session lock;
- leaderboard, sectors, mini-sectors, tyres, weather, and Race Control;
- Team Radio playback and provisional championship projection;
- coherent custom display delay up to five minutes;
- raw recorder, deterministic replay, and self-contained ten-lap demo;
- race-day diagnostics, watchdog, and reconnection handling;
- circuit reference geometry and historical circuit context;
- portable SQLite Formula 1 history database;
- automated Python and frontend CI;
- Dependabot, security policy, contribution guide, and public-release checks.

### Security

- updated Next.js to a patched release;
- pinned patched Sharp and PostCSS transitive dependencies;
- excluded recordings, diagnostics, caches, environment files, and generated
  databases from version control.
