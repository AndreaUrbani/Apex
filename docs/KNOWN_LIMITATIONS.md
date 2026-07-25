# Known limitations

## Free live source

As verified on 25 July 2026, the legacy Formula 1 SignalR `/signalr/negotiate`
endpoint returns HTTP 401. The replacement ASP.NET SignalR Core endpoint at
`/signalrcore` negotiates anonymously and provides the public live timing topics.

The public initial snapshot does not currently include raw car telemetry or
GPS/track coordinates. The collector still requests `Position.z` and observes
the live channel because availability can change by session. If it does not
arrive, the verified track remains visible but all driver dots are explicitly
hidden.

## Static archives

Official static `jsonStream` files remain accessible for completed sessions and
support HTTP byte ranges. They are suitable for parser development and replay
tests. A completed-session archive is not equivalent to a live source, so the
project labels it `LOCAL REPLAY`, never live.

## Position precision

Formula 1/OpenF1 coordinates are approximate and do not contain reliable
lateral placement. The map is suitable for lap progress and relative car
location, not for judging the racing line or wheel-to-wheel overlap.

Pit-lane coordinates can sit roughly 15 metres from the main centerline. They
are shown when valid. Samples farther than 35 metres from the Hungaroring
centerline are rejected.

The timing wall and replay contain real data only. There is no synthetic driver,
timing, geometry, or marker fallback.
