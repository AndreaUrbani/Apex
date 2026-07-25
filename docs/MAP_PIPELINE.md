# Hungaroring map pipeline

## What is real

- Circuit key: `4`
- Geometry: 711 ordered centerline coordinates
- Turn labels: the 14 official turns
- Validation source: 2026 Hungarian Grand Prix qualifying `Position.z`
- Validation volume: 17,485 position frames / 300,836 non-zero coordinates
- Moving-car distance to centerline: 5.29 m at p90
- Prepared replay: real timing and matching real position frames from the same
  session window

The circuit asset is local, so the map shape does not depend on a third-party
request during the race. `scripts/build-hungaroring-assets.py` reproduces and
validates both the asset and the replay from downloaded source files.

## Live pipeline

```text
Position.z (base64 + raw DEFLATE)
        │
        ▼
timestamped X/Y/Z frames (~3.7–4.2 Hz)
        │
        ├── reject zero and malformed coordinates
        ├── require Hungaroring circuit key 4
        ├── require >= 2 Hz and >= 10 valid cars
        ├── reject samples > 35 m from centerline
        └── hide every dot after 2.5 s without Position.z
        │
        ▼
CSS-interpolated driver dots + System Log events
```

There is deliberately no mini-sector-to-map fallback. Mini-sectors remain
useful in the leaderboard, but their 22 steps are too coarse to represent a
moving car honestly.

## Source decision

1. Anonymous Formula 1 SignalR Core remains the zero-cost timing source. It now
   requests and probes `Position.z`, but the current anonymous snapshot does not
   expose it.
2. Completed-session Formula 1 archives provide real `Position.z` and are used
   for geometry validation and repeatable testing, never as a fake live source.
3. OpenF1 historical location data is free and updates at about 3.7 Hz.
   OpenF1 real-time access requires a paid subscription.
4. An authenticated F1 TV position channel is technically possible, but should
   use a local sign-in/token flow. Credentials must never be pasted into a
   chat, committed, logged, or included in diagnostics.

## Failure behavior

- Missing positions: track visible, `DOTS HIDDEN`, no car markers.
- Below 2 Hz: dots hidden.
- Fewer than 10 plausible cars: dots hidden.
- More than 2.5 seconds without a position packet: dots hidden and
  `MAP_POSITION_STALE` recorded.
- Decode error: dots hidden and `MAP_POSITION_INVALID` recorded.
- Recovery: dots return and `MAP_POSITION_RECOVERED` is recorded.
- Wrong circuit: Hungaroring dots remain hidden.
