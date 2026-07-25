# Race day runbook

## Tonight: three-minute confidence test

1. Run `./scripts/check-live-source.py`.
2. Confirm the JSON says `"ok": true`, `"transport": "signalrcore"`, and lists
   all required topics.
3. Run `./scripts/start-test.sh`.
4. Open `http://localhost:3000`.
5. Confirm the badge says `LOCAL REPLAY`, the table contains real drivers, all
   three sector groups contain colored mini-sector bars, and weather/Race
   Control are populated.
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

If the dashboard says `SOURCE OFFLINE`, do not trust the table: there is no demo
fallback. Keep the backend terminal visible and inspect its latest connection
error.

## During the session

- Do not stop the backend if the dashboard has a visual problem.
- Watch source badge, message count, last update, and recorder status.
- The current race MVP displays with zero artificial delay.
- Note the time of any visible mismatch or disconnect.

## After the session

1. Wait two minutes after the chequered flag.
2. Stop the app with `Ctrl+C`.
3. Confirm the newest `.ndjson.gz` file opens and contains records.
4. Do not move or upload the recording.
5. Record connection gaps, timing mismatches, tyre errors, and sync drift.
