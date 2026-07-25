# Known limitations

## Free live source

As verified on 25 July 2026, the legacy Formula 1 SignalR `/signalr/negotiate`
endpoint returns HTTP 401. The replacement ASP.NET SignalR Core endpoint at
`/signalrcore` negotiates anonymously and provides the public live timing topics.

The public topic set does not include raw car telemetry or GPS/track coordinates.
Those features must remain visibly unavailable (or be derived and labelled as
estimates) unless a separate authorized provider is configured.

## Static archives

Official static `jsonStream` files remain accessible for completed sessions and support HTTP byte ranges. They are suitable for parser development and replay tests. A completed-session archive is not equivalent to a live source, so the project must not label it live without a successful during-session validation.

## Dashboard data

Until the live source is restored or replaced, the visual dashboard uses clearly labeled synthetic data. Track geometry and marker movement are a technical prototype, not official positioning.
