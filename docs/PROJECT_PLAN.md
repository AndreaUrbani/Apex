# Race-only project plan

## Complete

1. Prove the free anonymous live feed and immutable raw recorder.
2. Normalize leaderboard, gaps, laps, tyres, sectors, weather, and Race Control.
3. Reject Practice, Qualifying, and Sprint sessions at the parser boundary.
4. Add race-wide states and per-driver operational tags.
5. Add watchdog, system log, downloadable report, and reconnection evidence.
6. Build a repeatable end-to-end replay from any valid local race recording.
7. Package one-command live and test startup.
8. Add a self-contained synthetic demo that works on a fresh clone.
9. Add circuit context, Team Radio, championship projection, and the local
   historical SQLite database.

## Race-day validation

1. Confirm the preflight reaches the free SignalR Core endpoint.
2. Confirm the display policy changes from `LOCKED_UNTIL_RACE` to
   `RACE_ENABLED` when the Race session becomes active.
3. Record and review the next complete Grand Prix.
4. Fix only evidence-backed race timing or state issues found in that recording.

No live driver-position map, qualifying mode, practice mode, sprint mode, or
paid provider is on the race-day roadmap. The synthetic demo remains isolated
from live mode and is always visibly labelled.
