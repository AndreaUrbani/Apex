# Formula 1 data catalog

Last direct audit: 25 July 2026, anonymous SignalR Core connection, 2026
Hungarian Grand Prix Qualifying selected. This file distinguishes data that was
actually delivered from data that can merely be requested.

## Anonymous live snapshot

| Topic | Delivered | Used now | Useful fields |
| --- | --- | --- | --- |
| `SessionInfo` | Yes | Yes | meeting, session identity, archive path |
| `SessionStatus` | Yes | Yes | started, finished, finalised |
| `ExtrapolatedClock` | Yes | Yes | remaining session time |
| `LapCount` | Race only | Yes | current and total race laps |
| `TrackStatus` | Yes | Yes | green, yellow, SC, VSC, red |
| `DriverList` | Yes | Yes | number, TLA, team, team colour |
| `TimingData` | Yes | Yes | order, gaps, intervals, laps, sectors, mini-sectors |
| `TimingAppData` | Yes | Yes | tyre compound, age, stint state |
| `RaceControlMessages` | Yes | Yes | flags, penalties, investigations, DRS, pit lane |
| `WeatherData` | Yes | Yes | air/track temperature, rain, wind, pressure |
| `TeamRadio` | Yes | Yes | UTC, car number, official MP3 path |
| `TimingStats` | Yes | Recorded | additional best-time statistics |
| `SessionData` | Yes | Recorded | status/series metadata |
| `TopThree` | Yes | Recorded | compact top-three state |
| `Heartbeat` | Yes | Yes | upstream UTC clock |

The collector subscribes to all rows above. Topics marked `Recorded` are kept
in the raw race evidence and topic counters but are not shown until they add
clear race-only value without duplicating the leaderboard.

## Team Radio contract

The free feed returns captures shaped like:

```json
{
  "Utc": "2026-07-25T15:09:42.958Z",
  "RacingNumber": "63",
  "Path": "TeamRadio/RUS_63_20260725_171310.mp3"
}
```

`SessionInfo.Path` plus `Path` resolves to the official static audio URL. There
is no transcript in the payload. Apex Live provides playback and deliberately
does not call a paid transcription API or manufacture text.

## Coordinates and telemetry

The finalized official session archive exposes `Position.z.jsonStream` and
`CarData.z.jsonStream`. Decoded positions use local Cartesian `X`, `Y`, `Z`
coordinates in tenths of a metre, not latitude/longitude. Those topics were not
present in the audited anonymous current-session snapshot, so they are not a
safe dependency for the live UI.

The static reference card uses a multi-circuit GeoJSON catalog from
[`bacinger/f1-circuits`](https://github.com/bacinger/f1-circuits). Selection is
performed from the circuit name and location supplied by `SessionInfo`. It has
no moving dots and is visibly labelled as a reference.

## Historical layer

The race-context loader uses the free, no-key
[Jolpica F1 API](https://github.com/jolpica/jolpica-f1/blob/main/docs/README.md).
It detects the matching Jolpica circuit, samples the latest available races and
stores the result under the private `.cache/race-context/` directory.

Checkpoints are calculated per historical race at 50% and 75% of that race's
actual lap count. The current UI activates those insights using the current
race's `LapCount.TotalLaps`; there are no circuit-specific lap constants. These
are descriptive historical correlations, never certainty or a forecast.

The backend also mirrors the project-maintained
[Jolpica database CSV dump](https://github.com/jolpica/jolpica-f1/blob/main/docs/database_dumps.md)
into `data/f1-history.sqlite`. All 18 source tables are retained, including
seasons, circuits, drivers, teams, rounds, sessions, classifications, laps, pit
stops, penalties and championships. The database contains every available
season; statistics use 2000 as their default lower bound.

The public dump is updated with a 14-day delay. The import records the source
URL, publication time and SHA-256 in `apex_metadata`, verifies the download,
builds a replacement database and only then swaps it into place. It is a
historical/statistical source, not a replacement for the current Formula 1
live-timing stream.

## Requested but not a live dependency

| Data | Current decision |
| --- | --- |
| `Position.z` / `CarData.z` live | Do not display until live delivery is directly verified |
| `ChampionshipPrediction` | Not delivered in the audited anonymous snapshot |
| Automatic radio transcript | Not present upstream; no paid service permitted |
| Qualifying/practice/sprint | Intentionally rejected by the race-only normalizer |
| Circuit geometry | Auto-selected by current session name/location; unavailable state on no match |
| Historical context | Built per detected circuit; previous-circuit cache is never reused |

## Live championship projection

The anonymous timing snapshot did not deliver `ChampionshipPrediction`, so the
dashboard does not depend on that topic. Instead it resolves the current round
from the detected season and circuit, loads the immutable driver and
constructor standings from the previous round through Jolpica, and adds the
points implied by the current live race classification. Every projected driver
and constructor row also shows its points deficit to the projected leader.

The panel is always labelled `PROVISIONAL`. It uses the FIA full-distance scale
while a race is running and applies the reduced-distance scales only if a
shortened race is chequered. Fastest lap adds no championship point. Final FIA
classification, penalties, disqualifications, countback and post-race changes
remain authoritative.
