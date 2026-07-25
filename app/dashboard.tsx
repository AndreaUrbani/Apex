"use client";

import { useEffect, useMemo, useRef, useState } from "react";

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
  start_position?: number;
  position_change?: number;
  catching?: boolean;
  lapped_laps?: number;
  last_lap_overall_fastest?: boolean;
  last_lap_personal_fastest?: boolean;
  notices?: Record<
    string,
    {
      label?: string;
      tone?: string;
      timestamp?: string;
      expires_at?: string;
      lap?: number;
    }
  >;
  sectors?: Sector[];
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
    type?: string | null;
    status?: string;
    is_race?: boolean | null;
    track_status?: string;
    track_status_code?: string | null;
    remaining?: string;
  };
  race?: {
    phase?: string;
    label?: string;
    tone?: string;
    drs?: "enabled" | "disabled" | "unknown";
    pit_lane?: "open" | "closed" | "unknown";
    yellow_sectors?: number[];
    chequered?: boolean;
    current_utc?: string | null;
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
    lap?: number;
    category?: string;
    flag?: string;
    scope?: string;
    driver_number?: string;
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

type StatusTag = { label: string; tone: string };

function noticeIsActive(
  notice: NonNullable<ApiDriver["notices"]>[string],
  currentLap: number,
  currentUtc?: string | null,
) {
  if (notice.expires_at && currentUtc) {
    const expires = new Date(notice.expires_at).getTime();
    const current = new Date(currentUtc).getTime();
    if (Number.isFinite(expires) && Number.isFinite(current)) {
      return current <= expires;
    }
  }
  if (
    notice.expires_at &&
    notice.lap !== undefined &&
    currentLap > notice.lap + 1
  ) {
    return false;
  }
  return true;
}

function driverStatusTags(
  driver: ApiDriver,
  currentLap: number,
  currentUtc?: string | null,
) {
  const noticePriority: Record<string, number> = {
    critical: 0,
    penalty: 1,
    warning: 2,
    blue: 3,
    muted: 4,
  };
  const tags: StatusTag[] = Object.values(driver.notices ?? {})
    .filter((notice) => noticeIsActive(notice, currentLap, currentUtc))
    .sort(
      (left, right) =>
        (noticePriority[left.tone ?? "muted"] ?? 9) -
        (noticePriority[right.tone ?? "muted"] ?? 9),
    )
    .map((notice) => ({
      label: text(notice.label),
      tone: notice.tone ?? "muted",
    }));

  if (driver.retired) {
    tags.push({
      label: numeric(driver.laps, 0) === 0 ? "DNS" : "DNF",
      tone: "critical",
    });
  } else if (driver.stopped) {
    tags.push({ label: "STOPPED", tone: "critical" });
  } else if (driver.in_pit) {
    tags.push({ label: "PIT", tone: "pit" });
  } else if (driver.pit_out) {
    tags.push({ label: "PIT OUT", tone: "pit" });
  } else if ((driver.lapped_laps ?? 0) > 0) {
    tags.push({
      label: `+${driver.lapped_laps}L`,
      tone: "lapped",
    });
  } else if (driver.last_lap_overall_fastest) {
    tags.push({ label: "FASTEST", tone: "fastest" });
  } else if (driver.catching) {
    tags.push({ label: "CLOSING", tone: "positive" });
  } else if ((driver.position_change ?? 0) !== 0) {
    const change = driver.position_change ?? 0;
    tags.push({
      label: change > 0 ? `▲ ${change}` : `▼ ${Math.abs(change)}`,
      tone: change > 0 ? "positive" : "negative",
    });
  } else {
    tags.push({ label: "RACING", tone: "neutral" });
  }

  const seen = new Set<string>();
  return tags.filter((tag) => {
    if (seen.has(tag.label)) return false;
    seen.add(tag.label);
    return true;
  }).slice(0, 2);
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
  const raceOnlyLocked = snapshot?.session?.is_race === false;
  const race = snapshot?.race;
  const raceControl = [...(snapshot?.race_control ?? [])]
    .filter(
      (item) =>
        !(
          item.flag?.toUpperCase() === "BLUE" &&
          item.scope?.toLowerCase() === "driver"
        ),
    )
    .reverse()
    .slice(0, 10);

  return (
    <main className="timing-wall">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">A</span>
          <div>
            <strong>APEX LIVE</strong>
            <small>RACE CONTROL CONSOLE</small>
          </div>
        </div>

        <div className="session-copy">
          <span>{text(snapshot?.session?.location, "HUNGARORING")}</span>
          <strong>
            {text(snapshot?.session?.meeting, "HUNGARIAN GRAND PRIX")}
          </strong>
          <small>
            {raceOnlyLocked
              ? `${text(snapshot?.session?.name)} · HIDDEN`
              : text(snapshot?.session?.name, "WAITING FOR RACE")}
          </small>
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

      <section
        className={`race-state-bar ${race?.tone ?? "muted"}`}
        aria-label="Race state"
      >
        <div className="race-phase">
          <span>RACE STATE</span>
          <strong>{text(race?.label, "WAITING FOR RACE")}</strong>
        </div>
        {!raceOnlyLocked && (
          <div className="race-state-tags">
            <span className={`race-chip drs-${race?.drs ?? "unknown"}`}>
              DRS {text(race?.drs, "UNKNOWN").toUpperCase()}
            </span>
            <span className={`race-chip pit-${race?.pit_lane ?? "unknown"}`}>
              PIT LANE {text(race?.pit_lane, "UNKNOWN").toUpperCase()}
            </span>
            {(race?.yellow_sectors ?? []).map((sector) => (
              <span className="race-chip yellow-sector" key={sector}>
                YELLOW S{sector}
              </span>
            ))}
            <span
              className={`race-chip ${
                Number(snapshot?.weather?.rainfall ?? 0) > 0 ? "wet" : "dry"
              }`}
            >
              {Number(snapshot?.weather?.rainfall ?? 0) > 0
                ? "RAIN"
                : "DRY TRACK"}
            </span>
          </div>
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

      {raceOnlyLocked ? (
        <section className="race-mode-lock">
          <span>SESSION FILTERED</span>
          <strong>RACE MODE ONLY</strong>
          <p>
            {text(snapshot?.session?.name, "This session")} is intentionally
            hidden. Apex Live displays only the Grand Prix race: no practice,
            qualifying or sprint data can enter the timing wall.
          </p>
          <div>
            CURRENT SESSION <b>{text(snapshot?.session?.type)}</b>
          </div>
        </section>
      ) : (
      <div className="content-grid">
        <section className="leaderboard" aria-label="Live leaderboard">
          <div className="table-scroll">
            <div className="timing-head timing-grid">
              <span>POS</span>
              <span>DRIVER</span>
              <span>TYRE</span>
              <span>STATUS</span>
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
                const statusTags = driverStatusTags(
                  driver,
                  snapshot?.session?.lap ?? 0,
                  snapshot?.race?.current_utc,
                );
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
                    <span className="driver-status-tags">
                      {statusTags.map((tag) => (
                        <b className={tag.tone} key={tag.label}>
                          {tag.label}
                        </b>
                      ))}
                    </span>
                    <b className="numeric">{text(driver.interval)}</b>
                    <b className="numeric gap">{gap}</b>
                    <b
                      className={`numeric ${
                        driver.last_lap_overall_fastest
                          ? "purple"
                          : driver.last_lap_personal_fastest
                            ? "green"
                            : ""
                      }`}
                    >
                      {text(driver.last_lap)}
                    </b>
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
            <h2>
              RACE CONTROL <small>BLUE FLAGS → DRIVER TAGS</small>
            </h2>
            <div className="control-list">
              {raceControl.length === 0 && (
                <div className="control-empty">NO MESSAGES YET</div>
              )}
              {raceControl.map((item, index) => (
                <article
                  className={`flag-${(item.flag ?? "").toLowerCase().replaceAll(" ", "-")}`}
                  key={`${item.timestamp}-${item.message}-${index}`}
                >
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
      )}

      <footer>
        <span>
          RACE ONLY · REAL DATA · NO DEMO FALLBACK · ZERO DISPLAY DELAY
        </span>
        <span>
          {raceOnlyLocked ? "SESSION LOCKED" : `${drivers.length} DRIVERS`} ·{" "}
          {sourceLabel}
        </span>
      </footer>
    </main>
  );
}
