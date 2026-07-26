# Race state model

The dashboard is intentionally a single-purpose Grand Prix race console.
Session identity is checked before timing data is accepted:

- `Type: Race` and `Name: Race` → timing wall enabled
- Practice, Qualifying, Sprint, Sprint Shootout, or unknown → timing wall locked

## Global race states

| UI label | Primary source |
| --- | --- |
| Waiting for race | No Race session identified yet |
| Pre-race | Race selected, session inactive |
| Formation lap / Extra formation lap | Race Control start-procedure message |
| Aborted start / Delayed start | Race Control start-procedure message |
| Race start | Session started before stable TrackStatus |
| Green flag | TrackStatus `1` |
| Yellow flag | TrackStatus `2` |
| Safety Car | TrackStatus `4` |
| Red flag | TrackStatus `5` |
| Virtual Safety Car | TrackStatus `6` |
| VSC ending | TrackStatus `7` |
| Final lap | Current lap equals scheduled total |
| Chequered flag | Race Control chequered flag |
| Finished | SessionStatus Finished, Finalised, or Ends |

The global bar also tracks DRS enabled/disabled, pit lane open/closed, yellow
track sectors, and wet/dry conditions.

## Driver tags

The status column shows at most the highest-priority operational tags:

- `BLACK FLAG`, `DSQ`, `DNF`, `DNS`, `STOPPED`
- `STOP&GO`, `DRIVE THROUGH`, time penalties, `PENALTY SERVED`
- `INVESTIGATION`, `NOTED`, `WARNING`, `LAP DELETED`
- `BLUE FLAG`, `PIT`, `PIT OUT`, and laps down
- `FASTEST`, `CLOSING`, position gained/lost, or `RACING`

Race Control messages remain visible alongside the summary tags. Temporary
notices expire using the feed heartbeat so a stale browser clock cannot change
historical replay behavior.

## Safe failure policy

There is no demo fallback. Missing or incompatible source data produces an
explicit waiting, locked, stale, or offline state. The diagnostic report records
session identity, display policy, race state, driver notices, topic counts, and
recent source transitions for incident handoff.

## Last completed race

In live mode, a complete Race with a valid classification is persisted locally.
The API serves that immutable final snapshot across restarts while the upstream
feed is inactive or still points to the completed weekend.

The snapshot is released when a different meeting reports FP1 as started. A
later session from the different meeting also proves that the new weekend has
already started and releases it immediately. Demo and replay never overwrite
the live final snapshot.
