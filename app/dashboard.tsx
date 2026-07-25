"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import hungaroringTrack from "@/public/tracks/hungaroring-2026.json";

type Sector = {
  value?: string | null;
  status?: number;
  overall_fastest?: boolean;
  personal_fastest?: boolean;
  segments?: number[];
};

type ApiDriver = {
  number?: string;
  code?: string;
  team?: string;
  team_color?: string;
  gap?: string | null;
  interval?: string | null;
  position?: string | number | null;
  last_lap?: string | null;
  best_lap?: string | null;
  tyre?: string;
  tyre_age?: string | number;
  tyre_new?: boolean;
  in_pit?: boolean;
  pit_out?: boolean;
  stopped?: boolean;
  retired?: boolean;
  laps?: string | number;
  pit_stops?: string | number;
  line?: string | number;
  sectors?: Sector[];
};

type MapPosition = {
  x?: number;
  y?: number;
  z?: number;
  status?: string;
  timestamp?: string;
};

type Snapshot = {
  connection?: {
    status?: string;
    message_count?: number;
    last_update?: string;
    last_error?: string | null;
    source_thread_alive?: boolean;
  };
  recorder?: { active?: boolean; file?: string };
  session?: {
    name?: string;
    meeting?: string;
    location?: string;
    lap?: number;
    total_laps?: number;
    track_status?: string;
    remaining?: string;
    circuit_key?: number;
    year?: number;
  };
  map?: {
    status?: "unavailable" | "invalid" | "verified" | "stale";
    reason?: string | null;
    source?: string | null;
    sample_rate_hz?: number;
    last_transport_update?: string | null;
    last_sample_at?: string | null;
    positions?: Record<string, MapPosition>;
  };
  weather?: {
    air_temp?: string;
    track_temp?: string;
    rainfall?: string;
    humidity?: string;
    pressure?: string;
    wind_speed?: string;
    wind_direction?: string;
  };
  race_control?: Array<{
    timestamp?: string;
    category?: string;
    message?: string;
  }>;
  playback?: {
    delay_seconds?: number;
    buffer_available_seconds?: number;
    ready?: boolean;
  };
  diagnostics?: {
    health?: "starting" | "waiting" | "healthy" | "warning" | "critical";
    stale_for_seconds?: number | null;
    event_count?: number;
    event_log?: string | null;
    report_file?: string;
    recent_events?: Array<{
      sequence?: number;
      timestamp?: string;
      level?: "info" | "warning" | "error";
      code?: string;
      message?: string;
      details?: Record<string, unknown>;
    }>;
  };
  drivers?: Record<string, ApiDriver>;
};

const SOCKET_URL = "ws://127.0.0.1:8000/ws";
const REPORT_URL = "http://127.0.0.1:8000/diagnostics/report";
const DOWNLOAD_URL = "http://127.0.0.1:8000/diagnostics/download";
const SECTOR_SIZES = [7, 9, 6];
const MAP_PADDING = 360;
const MAP_OUTLIER_DISTANCE = 350;

function rotatePoint(x: number, y: number) {
  const radians = (hungaroringTrack.rotation_degrees * Math.PI) / 180;
  return {
    x: x * Math.cos(radians) - y * Math.sin(radians),
    y: x * Math.sin(radians) + y * Math.cos(radians),
  };
}

function distanceFromTrack(x: number, y: number) {
  let closest = Number.POSITIVE_INFINITY;
  for (const point of hungaroringTrack.points) {
    const deltaX = x - point.x;
    const deltaY = y - point.y;
    closest = Math.min(closest, Math.hypot(deltaX, deltaY));
  }
  return closest;
}

function numeric(value: unknown, fallback = 999) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function text(value: unknown, fallback = "—") {
  if (value === null || value === undefined || value === "") return fallback;
  return String(value);
}

function clock(value?: string) {
  if (!value) return "—";
  const parsed = new Date(value);
  if (!Number.isNaN(parsed.getTime())) {
    return parsed.toLocaleTimeString("it-IT", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  }
  return value.slice(0, 8);
}

function compoundLabel(compound?: string) {
  const value = (compound ?? "?").toUpperCase().slice(0, 1);
  return ["S", "M", "H", "I", "W"].includes(value) ? value : "?";
}

function compoundClass(compound?: string) {
  return {
    S: "soft",
    M: "medium",
    H: "hard",
    I: "intermediate",
    W: "wet",
  }[compoundLabel(compound)] ?? "unknown";
}

function segmentClass(status = 0) {
  if (status === 2064) return "purple";
  if (status === 2049) return "yellow";
  if (status === 2048 || status === 2051) return "green";
  if (status > 0) return "blue";
  return "off";
}

function MiniSectors({
  sector,
  size,
  label,
}: {
  sector?: Sector;
  size: number;
  label: string;
}) {
  const segments = Array.from(
    { length: size },
    (_, index) => sector?.segments?.[index] ?? 0,
  );
  const valueClass = sector?.overall_fastest
    ? "purple"
    : sector?.personal_fastest
      ? "green"
      : "";

  return (
    <div className="sector-cell" aria-label={`${label}: ${text(sector?.value)}`}>
      <div className="mini-sector-strip" aria-hidden="true">
        {segments.map((status, index) => (
          <i key={index} className={segmentClass(status)} />
        ))}
      </div>
      <b className={valueClass}>{text(sector?.value)}</b>
    </div>
  );
}

function WeatherItem({
  label,
  value,
  suffix = "",
}: {
  label: string;
  value?: string;
  suffix?: string;
}) {
  return (
    <div className="weather-item">
      <span>{label}</span>
      <b>{value ? `${value}${suffix}` : "—"}</b>
    </div>
  );
}

function HungaroringMap({
  snapshot,
  drivers,
}: {
  snapshot: Snapshot | null;
  drivers: ApiDriver[];
}) {
  const bounds = hungaroringTrack.bounds;
  const minX = bounds.min_x - MAP_PADDING;
  const minY = bounds.min_y - MAP_PADDING;
  const width = bounds.max_x - bounds.min_x + MAP_PADDING * 2;
  const height = bounds.max_y - bounds.min_y + MAP_PADDING * 2;
  const path = hungaroringTrack.points
    .map(
      (point, index) =>
        `${index === 0 ? "M" : "L"} ${point.x.toFixed(1)} ${point.y.toFixed(1)}`,
    )
    .join(" ");
  const driverDirectory = new Map(
    drivers.map((driver) => [String(driver.number), driver]),
  );
  const projected = Object.entries(snapshot?.map?.positions ?? {})
    .map(([number, position]) => {
      if (typeof position.x !== "number" || typeof position.y !== "number") {
        return null;
      }
      const point = rotatePoint(position.x, position.y);
      const distance = distanceFromTrack(point.x, point.y);
      if (distance > MAP_OUTLIER_DISTANCE) return null;
      return {
        number,
        driver: driverDirectory.get(number),
        x: ((point.x - minX) / width) * 100,
        y: ((point.y - minY) / height) * 100,
        distance,
      };
    })
    .filter((position) => position !== null);

  const circuitMatches =
    snapshot?.session?.circuit_key === undefined ||
    snapshot?.session?.circuit_key === null ||
    Number(snapshot.session.circuit_key) === hungaroringTrack.circuit_key;
  const sampleRate = snapshot?.map?.sample_rate_hz ?? 0;
  const positionReady =
    circuitMatches &&
    snapshot?.map?.status === "verified" &&
    sampleRate >= 2 &&
    projected.length >= 10;
  const hiddenCount =
    Object.keys(snapshot?.map?.positions ?? {}).length - projected.length;

  return (
    <section className="rail-section circuit-map">
      <header className="map-heading">
        <div>
          <span>LIVE TRACK</span>
          <h2>HUNGARORING</h2>
        </div>
        <div className={`map-quality ${positionReady ? "verified" : "offline"}`}>
          <i />
          <strong>{positionReady ? "GPS VERIFIED" : "DOTS HIDDEN"}</strong>
          <small>{sampleRate ? `${sampleRate.toFixed(1)} HZ` : "NO POSITION FEED"}</small>
        </div>
      </header>

      <div
        className="map-stage"
        style={{ aspectRatio: `${width} / ${height}` }}
      >
        <svg
          viewBox={`${minX} ${minY} ${width} ${height}`}
          role="img"
          aria-label="Verified Hungaroring circuit centerline"
        >
          <path className="track-shadow" d={`${path} Z`} />
          <path className="track-edge" d={`${path} Z`} />
          <path className="track-line" d={`${path} Z`} />
          <line
            className="start-finish"
            x1={hungaroringTrack.start_finish.x - 115}
            x2={hungaroringTrack.start_finish.x + 115}
            y1={hungaroringTrack.start_finish.y}
            y2={hungaroringTrack.start_finish.y}
          />
          {hungaroringTrack.corners.map((corner) => (
            <g className="corner-label" key={corner.number}>
              <circle cx={corner.x} cy={corner.y} r="105" />
              <text x={corner.x} y={corner.y + 35}>
                {corner.number}
              </text>
            </g>
          ))}
        </svg>

        {positionReady &&
          projected.map(({ number, driver, x, y, distance }) => (
            <div
              className="driver-dot"
              key={number}
              style={{
                left: `${x}%`,
                top: `${y}%`,
                color: driver?.team_color ?? "#f4f5f6",
                zIndex: 100 - numeric(driver?.position, 99),
              }}
              title={`${text(driver?.code, number)} · ${Math.round(distance / 10)} m from centerline`}
            >
              <i />
              <b>{text(driver?.code, number)}</b>
            </div>
          ))}

        {!positionReady && (
          <div className="map-unavailable">
            <strong>LIVE POSITION UNAVAILABLE</strong>
            <span>
              {circuitMatches
                ? snapshot?.map?.reason ??
                  "Waiting for verified Position.z coordinates"
                : "Current session is not the Hungaroring"}
            </span>
          </div>
        )}
      </div>

      <div className="map-footer">
        <span>711-POINT CENTERLINE · VALIDATED AGAINST 2026 POSITION.Z</span>
        <span>
          {positionReady
            ? `${projected.length} CARS · ${hiddenCount > 0 ? `${hiddenCount} OUTLIERS HIDDEN` : "ALL VALID"}`
            : "NO MINI-SECTOR ESTIMATION"}
        </span>
      </div>
    </section>
  );
}

export default function Dashboard() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [socketState, setSocketState] = useState<
    "connecting" | "connected" | "offline"
  >("connecting");
  const [systemLogOpen, setSystemLogOpen] = useState(false);
  const socketRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    let retry: number | undefined;
    let disposed = false;

    const connect = () => {
      if (disposed) return;
      setSocketState("connecting");
      const socket = new WebSocket(SOCKET_URL);
      socketRef.current = socket;

      socket.onopen = () => {
        setSocketState("connected");
        socket.send(JSON.stringify({ delay: 0 }));
      };
      socket.onmessage = (event) => {
        try {
          setSnapshot(JSON.parse(event.data) as Snapshot);
        } catch {
          setSocketState("offline");
        }
      };
      socket.onerror = () => setSocketState("offline");
      socket.onclose = () => {
        if (disposed) return;
        setSocketState("offline");
        retry = window.setTimeout(connect, 2000);
      };
    };

    connect();
    return () => {
      disposed = true;
      if (retry !== undefined) window.clearTimeout(retry);
      socketRef.current?.close();
    };
  }, []);

  const drivers = useMemo(
    () =>
      Object.entries(snapshot?.drivers ?? {})
        .map(([number, driver]) => ({ ...driver, number: driver.number ?? number }))
        .sort(
          (left, right) =>
            numeric(left.position, numeric(left.line)) -
            numeric(right.position, numeric(right.line)),
        ),
    [snapshot?.drivers],
  );

  const feedStatus = snapshot?.connection?.status ?? "waiting";
  const feedHealth = snapshot?.diagnostics?.health ?? "starting";
  const feedStale = feedHealth === "warning" || feedHealth === "critical";
  const replay = feedStatus === "replay";
  const sourceReady =
    socketState === "connected" &&
    (replay || feedStatus === "live" || feedStatus === "connected");
  const sourceLabel = feedStale
    ? "FEED STALE"
    : replay
      ? "LOCAL REPLAY"
    : sourceReady
      ? "F1 API LIVE"
      : socketState === "connecting"
        ? "CONNECTING"
        : "SOURCE OFFLINE";
  const trackStatus = snapshot?.session?.track_status ?? "WAITING";
  const raceControl = [...(snapshot?.race_control ?? [])].reverse().slice(0, 10);

  return (
    <main className="timing-wall">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">A</span>
          <div>
            <strong>APEX LIVE</strong>
            <small>UNOFFICIAL LIVE TIMING</small>
          </div>
        </div>

        <div className="session-copy">
          <span>{text(snapshot?.session?.location, "HUNGARORING")}</span>
          <strong>
            {text(snapshot?.session?.meeting, "HUNGARIAN GRAND PRIX")}
          </strong>
          <small>{text(snapshot?.session?.name, "WAITING FOR SESSION")}</small>
        </div>

        <div className="session-state">
          <span className="session-clock">
            TIME <b>{text(snapshot?.session?.remaining)}</b>
          </span>
          <span className="lap-count">
            LAP <b>{snapshot?.session?.lap ?? "—"}</b>
            <em>/ {snapshot?.session?.total_laps || "—"}</em>
          </span>
          <span
            className={`track-flag ${
              trackStatus.toLowerCase().includes("green") ? "green" : ""
            }`}
          >
            {trackStatus}
          </span>
          <span
            className={`source-badge ${
              feedStale ? "warning" : sourceReady ? "ready" : "offline"
            }`}
          >
            <i />
            {sourceLabel}
          </span>
        </div>
      </header>

      <section className="status-strip" aria-label="Source health">
        <span>
          TRANSPORT <b>SIGNALR CORE</b>
        </span>
        <span>
          MESSAGES <b>{snapshot?.connection?.message_count ?? 0}</b>
        </span>
        <span>
          LAST UPDATE <b>{clock(snapshot?.connection?.last_update)}</b>
        </span>
        <span>
          RECORDER{" "}
          <b className={snapshot?.recorder?.active ? "ok" : ""}>
            {snapshot?.recorder?.active ? "ACTIVE" : "OFF"}
          </b>
        </span>
        <button
          className={`system-log-trigger ${feedHealth}`}
          onClick={() => setSystemLogOpen((value) => !value)}
          aria-expanded={systemLogOpen}
        >
          SYSTEM LOG
          <b>{feedHealth.toUpperCase()}</b>
          <i>{snapshot?.diagnostics?.event_count ?? 0}</i>
        </button>
        {snapshot?.connection?.last_error && (
          <span className="source-error">
            ERROR <b>{snapshot.connection.last_error}</b>
          </span>
        )}
      </section>

      {systemLogOpen && (
        <section className="diagnostics-panel" aria-label="Race day system log">
          <header>
            <div>
              <span>RACE-DAY BLACK BOX</span>
              <strong>SYSTEM LOG</strong>
            </div>
            <button
              onClick={() => setSystemLogOpen(false)}
              aria-label="Close system log"
            >
              ×
            </button>
          </header>

          <div className={`diagnostic-health ${feedHealth}`}>
            <span>FEED HEALTH</span>
            <strong>{feedHealth.toUpperCase()}</strong>
            {feedStale && (
              <b>{snapshot?.diagnostics?.stale_for_seconds ?? 0}s without data</b>
            )}
          </div>

          <p className="diagnostic-help">
            Se qualcosa non funziona, scarica questo report e allegalo alla
            conversazione: contiene stato, errori, topic ed eventi recenti.
          </p>

          <div className="diagnostic-actions">
            <a href={REPORT_URL} target="_blank" rel="noreferrer">
              OPEN JSON
            </a>
            <a href={DOWNLOAD_URL}>DOWNLOAD REPORT</a>
          </div>

          <div className="diagnostic-paths">
            <span>LATEST REPORT</span>
            <code>{snapshot?.diagnostics?.report_file ?? "Waiting…"}</code>
            <span>EVENT LOG</span>
            <code>{snapshot?.diagnostics?.event_log ?? "Waiting…"}</code>
          </div>

          <div className="diagnostic-events">
            {[...(snapshot?.diagnostics?.recent_events ?? [])]
              .reverse()
              .map((event) => (
                <article
                  className={event.level ?? "info"}
                  key={`${event.sequence}-${event.timestamp}-${event.code}`}
                >
                  <time>{clock(event.timestamp)}</time>
                  <div>
                    <strong>{text(event.code, "SYSTEM_EVENT")}</strong>
                    <p>{text(event.message)}</p>
                  </div>
                </article>
              ))}
          </div>
        </section>
      )}

      <div className="content-grid">
        <section className="leaderboard" aria-label="Live leaderboard">
          <div className="table-scroll">
            <div className="timing-head timing-grid">
              <span>POS</span>
              <span>DRIVER</span>
              <span>TYRE</span>
              <span>PIT</span>
              <span>INT</span>
              <span>GAP</span>
              <span>LAST</span>
              <span>BEST</span>
              <span className="sectors-label">SECTORS / MINI SECTORS</span>
            </div>

            <div className="timing-body">
              {drivers.length === 0 && (
                <div className="empty-state">
                  <strong>
                    {socketState === "offline"
                      ? "SOURCE OFFLINE"
                      : "WAITING FOR REAL TIMING DATA"}
                  </strong>
                  <span>
                    {socketState === "offline"
                      ? "Avvia ./scripts/start-local.sh. La dashboard non usa dati demo."
                      : "API collegata: la classifica apparirà al primo pacchetto TimingData."}
                  </span>
                </div>
              )}

              {drivers.map((driver, index) => {
                const position = numeric(driver.position, index + 1);
                const gap =
                  position === 1 ? text(driver.gap, "LEADER") : text(driver.gap);
                const pitState = driver.in_pit
                  ? "IN"
                  : driver.pit_out
                    ? "OUT"
                    : text(driver.pit_stops, "0");
                return (
                  <div
                    className={`timing-row timing-grid ${
                      driver.retired || driver.stopped ? "inactive" : ""
                    }`}
                    key={driver.number}
                  >
                    <b className="position">{position}</b>
                    <span className="driver-cell">
                      <i style={{ background: driver.team_color ?? "#777" }} />
                      <strong>{text(driver.code, driver.number)}</strong>
                      <small>{text(driver.team, `#${driver.number}`)}</small>
                    </span>
                    <span className={`tyre-cell ${compoundClass(driver.tyre)}`}>
                      <b>{compoundLabel(driver.tyre)}</b>
                      <small>{text(driver.tyre_age, "—")}L</small>
                    </span>
                    <span className={driver.in_pit ? "pit active" : "pit"}>
                      {pitState}
                    </span>
                    <b className="numeric">{text(driver.interval)}</b>
                    <b className="numeric gap">{gap}</b>
                    <b className="numeric">{text(driver.last_lap)}</b>
                    <b className="numeric best">{text(driver.best_lap)}</b>
                    <div className="sector-group">
                      {SECTOR_SIZES.map((size, sectorIndex) => (
                        <MiniSectors
                          key={sectorIndex}
                          sector={driver.sectors?.[sectorIndex]}
                          size={size}
                          label={`Sector ${sectorIndex + 1}`}
                        />
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        <aside className="side-rail">
          <HungaroringMap snapshot={snapshot} drivers={drivers} />

          <section className="rail-section weather">
            <h2>WEATHER</h2>
            <div className="weather-grid">
              <WeatherItem
                label="AIR"
                value={snapshot?.weather?.air_temp}
                suffix="°C"
              />
              <WeatherItem
                label="TRACK"
                value={snapshot?.weather?.track_temp}
                suffix="°C"
              />
              <WeatherItem
                label="HUMIDITY"
                value={snapshot?.weather?.humidity}
                suffix="%"
              />
              <WeatherItem
                label="PRESSURE"
                value={snapshot?.weather?.pressure}
                suffix=" mbar"
              />
              <WeatherItem
                label="RAINFALL"
                value={snapshot?.weather?.rainfall}
              />
              <WeatherItem
                label="WIND"
                value={snapshot?.weather?.wind_speed}
                suffix=" km/h"
              />
              <WeatherItem
                label="DIRECTION"
                value={snapshot?.weather?.wind_direction}
              />
            </div>
          </section>

          <section className="rail-section race-control">
            <h2>RACE CONTROL</h2>
            <div className="control-list">
              {raceControl.length === 0 && (
                <div className="control-empty">NO MESSAGES YET</div>
              )}
              {raceControl.map((item, index) => (
                <article key={`${item.timestamp}-${item.message}-${index}`}>
                  <header>
                    <time>{clock(item.timestamp)}</time>
                    <span>{text(item.category, "INFO")}</span>
                  </header>
                  <p>{text(item.message)}</p>
                </article>
              ))}
            </div>
          </section>
        </aside>
      </div>

      <footer>
        <span>
          REAL DATA ONLY · NO DEMO FALLBACK · ZERO DISPLAY DELAY
        </span>
        <span>
          {drivers.length} DRIVERS · {sourceLabel}
        </span>
      </footer>
    </main>
  );
}
