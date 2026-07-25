# Race day runbook

## Tonight: three-minute confidence test

1. Run `./scripts/check-live-source.py`.
2. Confirm the JSON says `"ok": true`, `"transport": "signalrcore"`, and lists
   all required topics. Check `Position.z.live_updates_in_8s` separately.
3. Run `./scripts/start-test.sh`.
4. Open `http://localhost:3000`.
5. Confirm the badge says `LOCAL REPLAY`, the map says `GPS VERIFIED` above
   2 Hz, the driver dots move, the table contains real drivers, all three sector
   groups contain colored mini-sector bars, and weather/Race Control are
   populated.
6. Stop the test with `Ctrl+C`.

## Sunday 26 July 2026

The Hungarian Grand Prix starts at **15:00 Europe/Rome** (13:00 UTC). Start the
collector by **14:30**.

1. Connect the Mac to power and a stable network.
2. Confirm at least 2 GB of free disk space.
3. Run `./scripts/check-live-source.py`.
4. If the preflight is green, run `./scripts/start-local.sh`.
5. Open `http://localhost:3000`.
6. Confirm the badge switches to `F1 API LIVE`.
7. Confirm `/health` returns `{"ok":true,...}`.
8. Confirm the message counter and last-update clock continue changing.
9. Confirm at least one real driver row appears when TimingData starts.
10. Open `SYSTEM LOG` once and confirm `FEED HEALTH` is `HEALTHY`.
11. For the map, require `GPS VERIFIED`, at least 2 Hz, and moving dots. If it
    says `DOTS HIDDEN`, keep using the timing wall; do not enable estimates.

If the dashboard says `SOURCE OFFLINE`, do not trust the table: there is no demo
fallback. Keep the backend terminal visible and inspect its latest connection
error.

## During the session

- Do not stop the backend if the dashboard has a visual problem.
- Watch source badge, message count, last update, and recorder status.
- Watch the map badge. `GPS VERIFIED` is trustworthy for progress around the
  lap; `DOTS HIDDEN` means position data failed its independent quality gate.
- The current race MVP displays with zero artificial delay.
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
session state, map status/sample rate, and the exact local paths of the evidence
files.

## After the session

1. Wait two minutes after the chequered flag.
2. Stop the app with `Ctrl+C`.
3. Confirm the newest `.ndjson.gz` file opens and contains records.
4. Do not move or upload the recording.
5. Record connection gaps, timing mismatches, tyre errors, and sync drift.
