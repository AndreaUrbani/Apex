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

The dashboard is race-only. Practice, qualifying, and sprint sessions are
deliberately locked and their TimingData is not ingested.

The dashboard has no synthetic fallback in live mode. If the anonymous source
is offline or has not selected the Race session, the UI says so instead of
showing invented timing. Circuit geometry is a static reference model; it does
not contain live driver positions.

Mini-sector availability is upstream-dependent. The UI preserves every segment
published by Formula 1's TimingData feed, but a segment can remain neutral or
blank when the source does not publish a usable status during the race.

Driver tags are operational summaries derived from timing fields and Race
Control messages. They improve scan speed but do not replace the complete Race
Control message when interpreting a steward decision.
