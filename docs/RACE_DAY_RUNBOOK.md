# Race day runbook

Per la procedura completa, inclusi demo, reset, significato degli stati e
timeline pre-gara, vedere [`GUIDA_OPERATIVA.md`](GUIDA_OPERATIVA.md).

## Tonight: three-minute confidence test

1. Run `./scripts/check-live-source.py`.
2. Confirm the JSON says `"ok": true`, `"transport": "signalrcore"`, and lists
   all required topics.
   Before the Grand Prix, `LOCKED_UNTIL_RACE` is the correct display policy.
   `LapCount` may appear in `race_topics_pending` until the Race session exists.
   `TeamRadio` should normally appear in `feature_topics_ready`; if it is
   pending, timing can still start and the radio tab will wait.
3. Do not run a full-race replay. The automated parser and production build
   checks are sufficient tonight.
4. If a visual confidence check is needed, run `./scripts/start-test.sh`, open
   `http://localhost:3000`, verify one populated timing screen, then stop it
   immediately with `Ctrl+C`.

For a full UI scenario check without replaying a real race, run
`./scripts/start-demo.sh`. The synthetic ten-lap flow is isolated and visibly
labelled `DEMO SIMULATION`; stop it before starting the live collector.

## Race day

Start the collector at least 30 minutes before the published race start.

1. Connect the Mac to power and a stable network.
2. Confirm at least 2 GB of free disk space.
3. Run `./scripts/check-live-source.py`.
   When the Race session is active, confirm `race_topics_ready` is `true`.
4. If the preflight is green, run `./scripts/start-local.sh`.
5. Open `http://localhost:3000`.
6. Confirm the badge switches to `F1 API LIVE`.
7. Confirm `/health` returns `{"ok":true,...}`.
8. Confirm the message counter and last-update clock continue changing.
9. Confirm the pre-race lock changes to the live race wall only when the
   session says `Race`.
10. Confirm at least one real driver row appears when TimingData starts.
11. Open `SYSTEM LOG` once and confirm `FEED HEALTH` is `HEALTHY` and the log
    contains `RACE_MODE_ENABLED`.
12. Open `TEAM RADIO`. The counter may remain `0` until Formula 1 publishes the
    first capture; when it changes, play one clip and confirm official audio.
13. Confirm the circuit card name matches `circuit_name` from the preflight and
    says `GEOJSON REFERENCE · NO LIVE DOTS`.
14. Confirm the historical card says `NOT A PREDICTION`.

If the dashboard says `SOURCE OFFLINE`, do not trust the table: there is no demo
fallback. Keep the backend terminal visible and inspect its latest connection
error.

## During the session

- Do not stop the backend if the dashboard has a visual problem.
- Watch source badge, message count, last update, and recorder status.
- The current race MVP displays with zero artificial delay.
- `RACE MODE ONLY` during Practice, Qualifying, or Sprint is intentional.
- Team Radio clips can arrive later than the related on-track moment.
- The free feed supplies Team Radio audio but no transcript.
- Note the time of any visible mismatch or disconnect.

## If something goes wrong

1. Do not immediately stop the backend: the recorder and black box should keep
   collecting evidence.
2. Open `SYSTEM LOG` in the dashboard.
3. Note whether feed health is `WARNING`, `CRITICAL`, or `HEALTHY`.
4. Click `DOWNLOAD REPORT`.
5. Attach `apex-live-diagnostic-report.json` to the Codex conversation and say
   the approximate time when the problem became visible.
6. If the report cannot be downloaded, attach
   `diagnostics/latest-report.json` directly from the project folder.
7. Keep the newest `diagnostics/race-day-*.ndjson` and
   `recordings/live-*.ndjson.gz` files in place until the incident is resolved.

The report is the fastest handoff because it includes source transitions,
stale/recovery events, the latest upstream error, active topics, driver count,
Team Radio capture count, session state, and the exact local paths of the
evidence files.

## After the session

1. Wait two minutes after the chequered flag.
2. Stop the app with `Ctrl+C`.
3. Confirm the newest `.ndjson.gz` file opens and contains records.
4. Do not move or upload the recording.
5. Record connection gaps, timing mismatches, tyre errors, and sync drift.
