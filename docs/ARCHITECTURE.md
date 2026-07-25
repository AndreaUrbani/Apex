# Architecture

```text
F1 live timing (`TimingData` + optional `Position.z`)
      │
      ▼
SignalR source ──► raw gzip NDJSON recorder
      │
      ▼
state normalizer ──► position decoder + map quality gate
      │
      ├──► five-minute snapshot buffer
      │          │
      │          ▼
      │     playback clock − delay
      │
      └──► FastAPI + local WebSocket ──► dashboard
```

The source, recorder, normalizer, buffer, API, and presentation are separate by design. A parser or frontend failure must not stop the raw recording. The raw stream stays local and is never committed.

## Internal event rules

Every incoming batch gets a local receipt timestamp and monotonic sequence before processing. Updates are partial and must be merged. Unknown topics remain observable through topic counters. Missing values must never erase the last valid value unless the feed explicitly clears it.

## Broadcast delay

Delay applies to a coherent state snapshot, not to individual widgets. Increasing delay selects an older snapshot; decreasing it advances the shared playback clock. The UI must wait until enough buffer is available before displaying spoiler-sensitive data.
