# Race day runbook

## Before the session

1. Connect the Mac to power and a stable network.
2. Confirm at least 2 GB of free disk space.
3. Start the app 45–60 minutes before the race.
4. Check `/health` and confirm the recorder is active.
5. Keep the terminal windows open.
6. Set the broadcast source and initial delay.

## During the session

- Do not stop the backend if the dashboard has a visual problem.
- Watch connection status, message count, recorder status, and buffer health.
- Recalibrate delay at the start or at a leader lap change.
- Note the time of any visible mismatch or disconnect.

## After the session

1. Wait two minutes after the chequered flag.
2. Stop the app with `Ctrl+C`.
3. Confirm the newest `.ndjson.gz` file opens and contains records.
4. Do not move or upload the recording.
5. Record connection gaps, timing mismatches, tyre errors, and sync drift.

