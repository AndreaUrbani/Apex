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
  archive?: {
    status?: "last_completed_race";
    saved_at?: string;
    meeting_identity?: string;
    reason?: string;
  };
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
    country?: string;
    circuit_key?: string | number | null;
    circuit_name?: string | null;
    year?: number | null;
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
  team_radio?: Array<{
    timestamp?: string;
    driver_number?: string;
    path?: string;
    audio_url?: string;
  }>;
  context?: {
    status?: "waiting" | "ready" | "unavailable";
    reason?: string | null;
    circuit?: {
      key?: string | number | null;
      name?: string | null;
      location?: string | null;
      length_m?: number | null;
      opened?: number | null;
      first_gp?: number | null;
      points?: number[][];
      bounds?: {
        min_x?: number;
        max_x?: number;
        min_y?: number;
        max_y?: number;
      };
      source?: {
        name?: string;
        license?: string;
        url?: string;
      };
    };
    history?: {
      status?: "waiting" | "loading" | "ready" | "unavailable";
      reason?: string | null;
      period?: { from?: number; to?: number; races?: number };
      aggregates?: {
        pole_wins?: {
          wins?: number;
          sample?: number;
          percentage?: number | null;
        };
        average_winner_grid?: number | null;
        most_successful_winner?: { name?: string; wins?: number };
        leader_conversion?: Record<
          string,
          {
            fraction?: number;
            wins?: number;
            sample?: number;
            percentage?: number | null;
          }
        >;
      };
    };
    championship?: {
      status?: "waiting" | "loading" | "ready" | "unavailable";
      reason?: string | null;
      season?: number;
      round?: number;
      baseline_round?: number;
      points_system?: number[];
      drivers?: Array<{
        position?: number | null;
        points?: number;
        wins?: number;
        driver_id?: string;
        number?: string;
        code?: string;
        name?: string;
        constructor_id?: string;
        constructor_name?: string;
      }>;
      constructors?: Array<{
        position?: number | null;
        points?: number;
        wins?: number;
        constructor_id?: string;
        name?: string;
      }>;
      source?: { name?: string; url?: string };
    };
  };
  playback?: {
    delay_seconds?: number;
    buffer_available_seconds?: number;
    ready?: boolean;
    static_final?: boolean;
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
const HUNGARORING_OFFICIAL_MAP =
  "https://media.formula1.com/image/upload/c_lfill,w_3392/q_auto/v1740000001/fom-website/2026/Hungary/2026trackhungaroringdetailed.webp";
const HUNGARORING_OFFICIAL_GUIDE =
  "https://www.formula1.com/en/latest/article/circuit-guide-everything-you-need-to-know-about-the-hungaroring.4ddtLbzLWLRjli7Y793jqh";

function numeric(value: unknown, fallback = 999) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function text(value: unknown, fallback = "—") {
  if (value === null || value === undefined || value === "") return fallback;
  return String(value);
}

function normalizedName(value: unknown) {
  return text(value, "")
    .toLowerCase()
    .replaceAll(/[^a-z0-9]/g, "");
}

function projectedPointsScale(
  lap: number,
  totalLaps: number,
  chequered: boolean,
) {
  if (!chequered || totalLaps <= 0) {
    return [25, 18, 15, 12, 10, 8, 6, 4, 2, 1];
  }
  const fraction = lap / totalLaps;
  if (fraction < 0.25) return [6, 4, 3, 2, 1];
  if (fraction < 0.5) return [13, 10, 8, 6, 5, 4, 3, 2, 1];
  if (fraction < 0.75) return [19, 14, 12, 10, 8, 6, 4, 3, 2, 1];
  return [25, 18, 15, 12, 10, 8, 6, 4, 2, 1];
}

function championshipProjection(
  context: Snapshot["context"],
  liveDrivers: ApiDriver[],
  lap: number,
  totalLaps: number,
  chequered: boolean,
) {
  const championship = context?.championship;
  if (championship?.status !== "ready") return null;

  const pointsScale = projectedPointsScale(lap, totalLaps, chequered);
  const liveByCode = new Map(
    liveDrivers
      .filter((driver) => driver.code)
      .map((driver) => [String(driver.code).toUpperCase(), driver]),
  );
  const liveByNumber = new Map(
    liveDrivers
      .filter((driver) => driver.number)
      .map((driver) => [String(driver.number), driver]),
  );
  const baselineDrivers = championship.drivers ?? [];
  const matchedNumbers = new Set<string>();

  const projectedDrivers = baselineDrivers.map((driver) => {
    const live =
      liveByCode.get(String(driver.code ?? "").toUpperCase()) ??
      liveByNumber.get(String(driver.number ?? ""));
    if (live?.number) matchedNumbers.add(String(live.number));
    const racePosition = numeric(live?.position, 0);
    const racePoints =
      racePosition > 0 ? (pointsScale[racePosition - 1] ?? 0) : 0;
    return {
      id: driver.driver_id ?? driver.code ?? driver.number ?? driver.name,
      code: driver.code ?? live?.code ?? driver.number ?? "—",
      name: driver.name ?? driver.code ?? "Unknown driver",
      number: driver.number ?? live?.number,
      constructorId: driver.constructor_id,
      constructorName: driver.constructor_name ?? live?.team ?? "Unknown team",
      previousPosition: numeric(driver.position, 999),
      previousPoints: numeric(driver.points, 0),
      racePosition,
      racePoints,
      wins: numeric(driver.wins, 0) + (racePosition === 1 ? 1 : 0),
      totalPoints: numeric(driver.points, 0) + racePoints,
    };
  });

  for (const live of liveDrivers) {
    if (!live.number || matchedNumbers.has(String(live.number))) continue;
    const racePosition = numeric(live.position, 0);
    const racePoints =
      racePosition > 0 ? (pointsScale[racePosition - 1] ?? 0) : 0;
    projectedDrivers.push({
      id: live.number,
      code: live.code ?? live.number,
      name: live.code ?? `#${live.number}`,
      number: live.number,
      constructorId: undefined,
      constructorName: live.team ?? "Unknown team",
      previousPosition: 999,
      previousPoints: 0,
      racePosition,
      racePoints,
      wins: racePosition === 1 ? 1 : 0,
      totalPoints: racePoints,
    });
  }

  projectedDrivers.sort(
    (left, right) =>
      right.totalPoints - left.totalPoints ||
      right.wins - left.wins ||
      left.previousPosition - right.previousPosition,
  );

  const constructorRows = (championship.constructors ?? []).map(
    (constructor) => ({
      id: constructor.constructor_id ?? constructor.name,
      name: constructor.name ?? "Unknown team",
      previousPosition: numeric(constructor.position, 999),
      previousPoints: numeric(constructor.points, 0),
      racePoints: 0,
      wins: numeric(constructor.wins, 0),
      totalPoints: numeric(constructor.points, 0),
    }),
  );
  const constructorById = new Map(
    constructorRows.map((constructor) => [constructor.id, constructor]),
  );

  for (const driver of projectedDrivers) {
    let constructor = driver.constructorId
      ? constructorById.get(driver.constructorId)
      : undefined;
    if (!constructor) {
      const target = normalizedName(driver.constructorName);
      constructor = constructorRows.find((candidate) => {
        const current = normalizedName(candidate.name);
        return (
          target === current ||
          (target && current && (target.includes(current) || current.includes(target)))
        );
      });
    }
    if (!constructor) {
      constructor = {
        id: driver.constructorName,
        name: driver.constructorName,
        previousPosition: 999,
        previousPoints: 0,
        racePoints: 0,
        wins: 0,
        totalPoints: 0,
      };
      constructorRows.push(constructor);
      constructorById.set(constructor.id, constructor);
    }
    constructor.racePoints += driver.racePoints;
    constructor.totalPoints += driver.racePoints;
    if (driver.racePosition === 1) constructor.wins += 1;
  }

  constructorRows.sort(
    (left, right) =>
      right.totalPoints - left.totalPoints ||
      right.wins - left.wins ||
      left.previousPosition - right.previousPosition,
  );

  const driverLeaderPoints = projectedDrivers[0]?.totalPoints ?? 0;
  const constructorLeaderPoints = constructorRows[0]?.totalPoints ?? 0;

  return {
    season: championship.season,
    round: championship.round,
    pointsScale,
    drivers: projectedDrivers.map((driver, index) => ({
      ...driver,
      position: index + 1,
      pointsBehindLeader: Math.max(
        0,
        driverLeaderPoints - driver.totalPoints,
      ),
      change:
        driver.previousPosition === 999
          ? 0
          : driver.previousPosition - (index + 1),
    })),
    constructors: constructorRows.map((constructor, index) => ({
      ...constructor,
      position: index + 1,
      pointsBehindLeader: Math.max(
        0,
        constructorLeaderPoints - constructor.totalPoints,
      ),
      change:
        constructor.previousPosition === 999
          ? 0
          : constructor.previousPosition - (index + 1),
    })),
  };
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

function CircuitModel({ context }: { context?: Snapshot["context"] }) {
  const circuit = context?.circuit;
  const points = circuit?.points ?? [];
  const bounds = circuit?.bounds;
  const isHungaroring =
    context?.status === "ready" &&
    text(circuit?.name).toLowerCase().includes("hungaroring");
  const geometryReady =
    context?.status === "ready" &&
    points.length >= 3 &&
    bounds?.min_x !== undefined &&
    bounds.max_x !== undefined &&
    bounds.min_y !== undefined &&
    bounds.max_y !== undefined;

  if (isHungaroring) {
    return (
      <section className="rail-section circuit-model">
        <header className="circuit-heading">
          <div>
            <span>OFFICIAL F1 CIRCUIT MAP</span>
            <h2>{text(circuit?.name, "HUNGARORING")}</h2>
          </div>
          <b>14 TURNS</b>
        </header>
        <div className="circuit-stage circuit-stage-official">
          {/* eslint-disable-next-line @next/next/no-img-element -- preserve official F1 artwork without transformation */}
          <img
            src={HUNGARORING_OFFICIAL_MAP}
            alt="Official Formula 1 Hungaroring circuit map with turns 1 through 14"
          />
        </div>
        <footer className="circuit-meta">
          <span>4.381 KM · 14 TURNS</span>
          <a
            href={HUNGARORING_OFFICIAL_GUIDE}
            target="_blank"
            rel="noreferrer"
          >
            SOURCE: FORMULA 1
          </a>
        </footer>
      </section>
    );
  }

  if (!geometryReady || !bounds) {
    return (
      <section className="rail-section circuit-model circuit-model-unavailable">
        <header className="circuit-heading">
          <div>
            <span>CIRCUIT MODEL</span>
            <h2>{text(circuit?.name, "WAITING FOR CIRCUIT")}</h2>
          </div>
          <b>AUTO</b>
        </header>
        <div>
          <strong>NO MATCHED GEOMETRY</strong>
          <span>
            {text(context?.reason, "Waiting for SessionInfo circuit metadata")}
          </span>
        </div>
      </section>
    );
  }

  const rawWidth = bounds.max_x - bounds.min_x;
  const rawHeight = bounds.max_y - bounds.min_y;
  const padding = Math.max(rawWidth, rawHeight) * 0.07;
  const minX = bounds.min_x - padding;
  const minY = bounds.min_y - padding;
  const width = rawWidth + padding * 2;
  const height = rawHeight + padding * 2;
  const path = points
    .map((point, index) => {
      const [x, y] = point;
      return `${index === 0 ? "M" : "L"} ${x.toFixed(1)} ${y.toFixed(1)}`;
    })
    .join(" ");
  const lengthLabel = circuit?.length_m
    ? `${(circuit.length_m / 1000).toFixed(3)} KM`
    : "LENGTH N/A";

  return (
    <section className="rail-section circuit-model">
      <header className="circuit-heading">
        <div>
          <span>AUTO-SELECTED CIRCUIT</span>
          <h2>{text(circuit?.name, "CURRENT CIRCUIT")}</h2>
        </div>
        <b>TRACK MODEL</b>
      </header>
      <div className="circuit-stage">
        <svg
          viewBox={`${minX} ${minY} ${width} ${height}`}
          role="img"
          aria-label={`${text(circuit?.name, "Current circuit")} reference layout`}
        >
          <path
            className="circuit-shadow"
            d={`${path} Z`}
            vectorEffect="non-scaling-stroke"
          />
          <path
            className="circuit-edge"
            d={`${path} Z`}
            vectorEffect="non-scaling-stroke"
          />
          <path
            className="circuit-line"
            d={`${path} Z`}
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        <span className="circuit-static-label">
          GEOJSON REFERENCE · NO LIVE DOTS
        </span>
      </div>
      <footer className="circuit-meta">
        <span>{lengthLabel}</span>
        <span>
          {points.length} POINTS · FIRST GP {text(circuit?.first_gp)}
        </span>
      </footer>
    </section>
  );
}

function historicalInsight(
  context: Snapshot["context"],
  lap: number,
  totalLaps: number,
  leader?: string,
) {
  const history = context?.history;
  const circuitName = text(context?.circuit?.name, "this circuit");
  const period = history?.period;
  const sampleLabel =
    period?.races && period.from && period.to
      ? `${period.races} RACES · ${period.from}–${period.to}`
      : "HISTORICAL SAMPLE LOADING";
  const aggregates = history?.aggregates;
  if (history?.status !== "ready" || !aggregates) {
    return {
      ready: false,
      eyebrow: "CIRCUIT HISTORY",
      value: "—",
      title:
        history?.status === "unavailable"
          ? "Historical context unavailable"
          : "Loading circuit history",
      body: text(
        history?.reason,
        `Preparing a circuit-specific sample for ${circuitName}.`,
      ),
      sample: "NO STALE CIRCUIT DATA DISPLAYED",
    };
  }

  const progress = totalLaps > 0 ? lap / totalLaps : 0;
  const checkpoints = Object.entries(
    aggregates.leader_conversion ?? {},
  )
    .filter(([, stat]) => stat.percentage !== null && stat.percentage !== undefined)
    .sort(
      ([, left], [, right]) =>
        numeric(right.fraction, 0) - numeric(left.fraction, 0),
    );
  const activeCheckpoint = checkpoints.find(
    ([, stat]) => progress >= numeric(stat.fraction, 2),
  );
  if (activeCheckpoint) {
    const [, stat] = activeCheckpoint;
    const checkpointLap = Math.max(
      1,
      Math.round(totalLaps * numeric(stat.fraction, 0)),
    );
    return {
      ready: true,
      eyebrow: `LEADER AFTER LAP ${checkpointLap}`,
      value: `${stat.percentage}%`,
      title: leader ? `${leader} leads the race` : "Late-race leader",
      body: `At ${circuitName}, the leader at this race-progress checkpoint won ${stat.wins} of ${stat.sample} comparable races.`,
      sample: sampleLabel,
    };
  }
  const stat = aggregates.pole_wins;
  return {
    ready: true,
    eyebrow: "PRE-RACE BASELINE",
    value: `${stat?.percentage ?? "—"}%`,
    title: `Pole conversion at ${circuitName}`,
    body: `${stat?.wins ?? 0} of ${stat?.sample ?? 0} winners in this circuit sample started from pole.`,
    sample: sampleLabel,
  };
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
  const [railTab, setRailTab] = useState<
    "race_control" | "team_radio" | "championship" | "insights"
  >("race_control");
  const [delaySeconds, setDelaySeconds] = useState(0);
  const socketRef = useRef<WebSocket | null>(null);
  const delayRef = useRef(0);

  const changeDelay = (seconds: number) => {
    delayRef.current = seconds;
    setDelaySeconds(seconds);
    const socket = socketRef.current;
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ delay: seconds }));
    }
  };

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
        socket.send(JSON.stringify({ delay: delayRef.current }));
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
  const sectorSizes = useMemo(
    () =>
      [0, 1, 2].map((sectorIndex) =>
        Math.max(
          1,
          ...drivers.map(
            (driver) => driver.sectors?.[sectorIndex]?.segments?.length ?? 0,
          ),
        ),
      ),
    [drivers],
  );

  const feedStatus = snapshot?.connection?.status ?? "waiting";
  const feedHealth = snapshot?.diagnostics?.health ?? "starting";
  const feedStale = feedHealth === "warning" || feedHealth === "critical";
  const replay = feedStatus === "replay";
  const demo = feedStatus === "demo";
  const archivedFinal =
    feedStatus === "archived_final" ||
    snapshot?.archive?.status === "last_completed_race";
  const sourceReady =
    socketState === "connected" &&
    (archivedFinal ||
      demo ||
      replay ||
      feedStatus === "live" ||
      feedStatus === "connected");
  const sourceLabel = archivedFinal
    ? "LAST GP FINAL"
    : feedStale
      ? "FEED STALE"
      : demo
      ? "DEMO SIMULATION"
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
  const teamRadio = [...(snapshot?.team_radio ?? [])].reverse();
  const leader = drivers.find((driver) => numeric(driver.position) === 1);
  const insight = historicalInsight(
    snapshot?.context,
    snapshot?.session?.lap ?? 0,
    snapshot?.session?.total_laps ?? 0,
    leader?.code ?? leader?.number,
  );
  const historyAggregates = snapshot?.context?.history?.aggregates;
  const historyPeriod = snapshot?.context?.history?.period;
  const championship = useMemo(
    () =>
      championshipProjection(
        snapshot?.context,
        drivers,
        snapshot?.session?.lap ?? 0,
        snapshot?.session?.total_laps ?? 0,
        snapshot?.race?.chequered === true,
      ),
    [
      snapshot?.context,
      snapshot?.race?.chequered,
      snapshot?.session?.lap,
      snapshot?.session?.total_laps,
      drivers,
    ],
  );

  return (
    <main className={`timing-wall ${demo ? "demo-mode" : ""}`}>
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">A</span>
          <div>
            <strong>APEX LIVE</strong>
            <small>RACE CONTROL CONSOLE</small>
          </div>
        </div>

        <div className="session-copy">
          <span>{text(snapshot?.session?.location, "WAITING FOR CIRCUIT")}</span>
          <strong>
            {text(snapshot?.session?.meeting, "WAITING FOR MEETING")}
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
          <label className="delay-control">
            DELAY
            <input
              aria-label="Display delay in seconds"
              type="number"
              min="0"
              max="300"
              step="1"
              value={delaySeconds}
              onChange={(event) =>
                changeDelay(
                  Math.min(300, Math.max(0, Number(event.target.value) || 0)),
                )
              }
            />
            <span>SEC</span>
          </label>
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
            } ${demo ? "demo" : ""}`}
          >
            <i />
            {sourceLabel}
          </span>
        </div>
      </header>

      <section className="status-strip" aria-label="Source health">
        <span>
          TRANSPORT{" "}
          <b>
            {archivedFinal
              ? "LOCAL FINAL SNAPSHOT"
              : demo
                ? "SYNTHETIC REPLAY"
                : "SIGNALR CORE"}
          </b>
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
            {archivedFinal && (
              <span className="race-chip">
                FINAL SNAPSHOT · HELD UNTIL NEXT FP1
              </span>
            )}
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
              <span>BEST</span>
              <span>LAST</span>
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
                    <b className="numeric best">{text(driver.best_lap)}</b>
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
                    <div className="sector-group">
                      {sectorSizes.map((size, sectorIndex) => (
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
          <CircuitModel context={snapshot?.context} />

          <div className="rail-quick-stack">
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

            <button
              className="race-insight-card"
              onClick={() => setRailTab("insights")}
            >
              <span>{insight.eyebrow}</span>
              <strong>{insight.value}</strong>
              <div>
                <b>{insight.title}</b>
                <small>{insight.body}</small>
              </div>
              <i>HISTORICAL PATTERN · NOT A PREDICTION</i>
            </button>
          </div>

          <section className="rail-section event-console">
            <nav aria-label="Live race data">
              <button
                className={railTab === "race_control" ? "active" : ""}
                onClick={() => setRailTab("race_control")}
              >
                RACE CONTROL <i>{raceControl.length}</i>
              </button>
              <button
                className={railTab === "team_radio" ? "active" : ""}
                onClick={() => setRailTab("team_radio")}
              >
                TEAM RADIO <i>{teamRadio.length}</i>
              </button>
              <button
                className={railTab === "championship" ? "active" : ""}
                onClick={() => setRailTab("championship")}
              >
                CHAMP.
              </button>
              <button
                className={railTab === "insights" ? "active" : ""}
                onClick={() => setRailTab("insights")}
              >
                INSIGHTS
              </button>
            </nav>

            {railTab === "race_control" && (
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
            )}

            {railTab === "team_radio" && (
              <div className="radio-list">
                <p className="radio-policy">
                  OFFICIAL FREE AUDIO · NO PAID TRANSCRIPTION
                </p>
                {teamRadio.length === 0 && (
                  <div className="control-empty">
                    WAITING FOR TEAM RADIO CAPTURES
                  </div>
                )}
                {teamRadio.map((item, index) => {
                  const driver =
                    snapshot?.drivers?.[String(item.driver_number ?? "")];
                  return (
                    <article
                      key={`${item.timestamp}-${item.path}-${index}`}
                    >
                      <header>
                        <div>
                          <strong>
                            {text(driver?.code, `#${item.driver_number}`)}
                          </strong>
                          <small>{text(driver?.team, "TEAM RADIO")}</small>
                        </div>
                        <time>{clock(item.timestamp)}</time>
                      </header>
                      {item.audio_url && (
                        <audio controls preload="none" src={item.audio_url}>
                          Team radio audio is not supported by this browser.
                        </audio>
                      )}
                    </article>
                  );
                })}
              </div>
            )}

            {railTab === "championship" && (
              <div className="championship-panel">
                <header>
                  <div>
                    <span>LIVE CHAMPIONSHIP PROJECTION</span>
                    <strong>
                      {championship
                        ? `${championship.season} · ROUND ${championship.round}`
                        : "STANDINGS UNAVAILABLE"}
                    </strong>
                  </div>
                  <b>PROVISIONAL</b>
                </header>
                {!championship && (
                  <div className="control-empty">
                    {text(
                      snapshot?.context?.championship?.reason,
                      "LOADING PRE-RACE CHAMPIONSHIP BASELINE",
                    )}
                  </div>
                )}
                {championship && (
                  <>
                    <p className="championship-policy">
                      PRE-RACE STANDINGS + CURRENT RACE POSITION · FINAL FIA
                      CLASSIFICATION MAY CHANGE THE RESULT
                    </p>
                    <div className="championship-grid">
                      <section>
                        <h3>DRIVERS</h3>
                        <div className="championship-list">
                          {championship.drivers.map((driver) => (
                            <article key={driver.id}>
                              <b>{driver.position}</b>
                              <div>
                                <strong>{driver.code}</strong>
                                <small>{driver.constructorName}</small>
                              </div>
                              <span className={driver.change > 0 ? "up" : driver.change < 0 ? "down" : ""}>
                                {driver.change > 0
                                  ? `▲${driver.change}`
                                  : driver.change < 0
                                    ? `▼${Math.abs(driver.change)}`
                                    : "—"}
                              </span>
                              <em>+{driver.racePoints}</em>
                              <small className="points-gap">
                                {driver.position === 1
                                  ? "LEADER"
                                  : `-${driver.pointsBehindLeader}`}
                              </small>
                              <strong>{driver.totalPoints} PTS</strong>
                            </article>
                          ))}
                        </div>
                      </section>
                      <section>
                        <h3>CONSTRUCTORS</h3>
                        <div className="championship-list">
                          {championship.constructors.map((constructor) => (
                            <article key={constructor.id}>
                              <b>{constructor.position}</b>
                              <div>
                                <strong>{constructor.name}</strong>
                                <small>TEAM TOTAL</small>
                              </div>
                              <span className={constructor.change > 0 ? "up" : constructor.change < 0 ? "down" : ""}>
                                {constructor.change > 0
                                  ? `▲${constructor.change}`
                                  : constructor.change < 0
                                    ? `▼${Math.abs(constructor.change)}`
                                    : "—"}
                              </span>
                              <em>+{constructor.racePoints}</em>
                              <small className="points-gap">
                                {constructor.position === 1
                                  ? "LEADER"
                                  : `-${constructor.pointsBehindLeader}`}
                              </small>
                              <strong>{constructor.totalPoints} PTS</strong>
                            </article>
                          ))}
                        </div>
                      </section>
                    </div>
                  </>
                )}
              </div>
            )}

            {railTab === "insights" && (
              <div className="insights-panel">
                <article className="insight-primary">
                  <span>{insight.eyebrow}</span>
                  <strong>{insight.value}</strong>
                  <h3>{insight.title}</h3>
                  <p>{insight.body}</p>
                  <small>{insight.sample}</small>
                </article>
                {historyAggregates && (
                  <div className="insight-stats">
                    <article>
                      <span>AVG WINNER GRID</span>
                      <b>
                        {historyAggregates.average_winner_grid
                          ? `P${historyAggregates.average_winner_grid.toFixed(1)}`
                          : "—"}
                      </b>
                    </article>
                    <article>
                      <span>TOP WINNER</span>
                      <b>
                        {text(
                          historyAggregates.most_successful_winner?.name,
                        )}
                      </b>
                      <small>
                        {text(
                          historyAggregates.most_successful_winner?.wins,
                          "0",
                        )}{" "}
                        WINS
                      </small>
                    </article>
                  </div>
                )}
                <p className="insight-method">
                  PYTHON-GENERATED LOCAL CACHE · JOLPICA{" "}
                  {historyPeriod?.from && historyPeriod?.to
                    ? `${historyPeriod.from}–${historyPeriod.to}`
                    : "CIRCUIT-SPECIFIC SAMPLE"}{" "}
                  · CORRELATION ONLY, NOT A FORECAST
                </p>
              </div>
            )}
          </section>
        </aside>
      </div>
      )}

      <footer>
        <span>
          {demo
            ? "DEMO · SYNTHETIC TEST DATA · 10 LAPS · NO LIVE API"
            : `RACE ONLY · REAL DATA · NO DEMO FALLBACK · ${
                delaySeconds === 0
                  ? "LIVE DISPLAY"
                  : `${delaySeconds}s DISPLAY DELAY`
              }`}
        </span>
        <span>
          {raceOnlyLocked ? "SESSION LOCKED" : `${drivers.length} DRIVERS`} ·{" "}
          {sourceLabel}
        </span>
      </footer>
    </main>
  );
}
