"use client";

import { useEffect, useMemo, useRef, useState } from "react";

type Driver = {
  number: string;
  code: string;
  team: string;
  teamColor: string;
  gap: string;
  interval: string;
  lastLap: string;
  bestLap: string;
  tyre: "S" | "M" | "H";
  tyreAge: number;
  progress?: number;
  position?: number;
};

type Snapshot = {
  connection?: { status?: string; message_count?: number; last_update?: string };
  recorder?: { active?: boolean; file?: string };
  session?: { name?: string; meeting?: string; location?: string; lap?: number; total_laps?: number; track_status?: string; remaining?: string };
  weather?: { air_temp?: string; track_temp?: string; rainfall?: string; humidity?: string };
  race_control?: Array<{ timestamp?: string; category?: string; message?: string }>;
  playback?: { delay_seconds?: number; buffer_available_seconds?: number; ready?: boolean };
  drivers?: Record<string, {
    number?: string;
    code?: string;
    team?: string;
    team_color?: string;
    gap?: string | null;
    interval?: string | null;
    position?: string | number | null;
    last_lap?: string | null;
    best_lap?: string | null;
    tyre?: "S" | "M" | "H";
    tyre_age?: number;
    progress?: number;
  }>;
};

const drivers: Driver[] = [
  { number: "4", code: "NOR", team: "McLaren", teamColor: "#ff8700", gap: "LEADER", interval: "—", lastLap: "1:20.814", bestLap: "1:19.942", tyre: "M", tyreAge: 8, progress: 0.77 },
  { number: "81", code: "PIA", team: "McLaren", teamColor: "#ff8700", gap: "+1.842", interval: "+1.842", lastLap: "1:20.992", bestLap: "1:20.104", tyre: "M", tyreAge: 8, progress: 0.73 },
  { number: "16", code: "LEC", team: "Ferrari", teamColor: "#e80020", gap: "+4.201", interval: "+2.359", lastLap: "1:21.104", bestLap: "1:20.208", tyre: "H", tyreAge: 12, progress: 0.66 },
  { number: "63", code: "RUS", team: "Mercedes", teamColor: "#27f4d2", gap: "+7.384", interval: "+3.183", lastLap: "1:21.220", bestLap: "1:20.087", tyre: "H", tyreAge: 12, progress: 0.59 },
  { number: "1", code: "VER", team: "Red Bull", teamColor: "#3671c6", gap: "+8.902", interval: "+1.518", lastLap: "1:21.007", bestLap: "1:19.998", tyre: "S", tyreAge: 4, progress: 0.54 },
  { number: "44", code: "HAM", team: "Ferrari", teamColor: "#e80020", gap: "+11.420", interval: "+2.518", lastLap: "1:21.338", bestLap: "1:20.432", tyre: "M", tyreAge: 9, progress: 0.47 },
  { number: "12", code: "ANT", team: "Mercedes", teamColor: "#27f4d2", gap: "+13.006", interval: "+1.586", lastLap: "1:21.442", bestLap: "1:20.390", tyre: "M", tyreAge: 9, progress: 0.41 },
  { number: "14", code: "ALO", team: "Aston Martin", teamColor: "#229971", gap: "+16.774", interval: "+3.768", lastLap: "1:21.609", bestLap: "1:20.712", tyre: "H", tyreAge: 14, progress: 0.35 },
  { number: "87", code: "BEA", team: "Haas", teamColor: "#b6babd", gap: "+18.120", interval: "+1.346", lastLap: "1:21.710", bestLap: "1:20.941", tyre: "M", tyreAge: 10, progress: 0.28 },
  { number: "10", code: "GAS", team: "Alpine", teamColor: "#00a1e8", gap: "+21.445", interval: "+3.325", lastLap: "1:21.982", bestLap: "1:21.020", tyre: "H", tyreAge: 15, progress: 0.2 },
];

const trackPoints = [
  [73, 79], [64, 84], [52, 86], [39, 84], [28, 77], [22, 67], [20, 55], [25, 44],
  [34, 38], [43, 37], [50, 31], [50, 22], [57, 15], [68, 14], [78, 20], [83, 30],
  [82, 41], [76, 48], [72, 57], [76, 67],
];

const tyreClass = { S: "soft", M: "medium", H: "hard" };

function pointFor(progress: number) {
  const index = Math.floor((progress % 1) * trackPoints.length);
  return trackPoints[index] ?? trackPoints[0];
}

export default function Dashboard() {
  const [delay, setDelay] = useState(30);
  const [selected, setSelected] = useState("4");
  const [syncOpen, setSyncOpen] = useState(false);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [backend, setBackend] = useState<"connecting" | "live" | "demo">("connecting");
  const [tick, setTick] = useState(0);
  const socketRef = useRef<WebSocket | null>(null);
  const delayRef = useRef(delay);

  useEffect(() => {
    const timer = window.setInterval(() => setTick((value) => value + 1), 800);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    let retry: number | undefined;
    let socket: WebSocket | undefined;
    const connect = () => {
      try {
        socket = new WebSocket("ws://127.0.0.1:8000/ws");
        socketRef.current = socket;
        socket.onopen = () => {
          setBackend("live");
          socket?.send(JSON.stringify({ delay: delayRef.current }));
        };
        socket.onmessage = (event) => setSnapshot(JSON.parse(event.data));
        socket.onerror = () => setBackend("demo");
        socket.onclose = () => {
          setBackend("demo");
          retry = window.setTimeout(connect, 5000);
        };
      } catch {
        setBackend("demo");
      }
    };
    connect();
    return () => {
      if (retry) window.clearTimeout(retry);
      socket?.close();
      socketRef.current = null;
    };
  }, []);

  useEffect(() => {
    delayRef.current = delay;
    if (socketRef.current?.readyState === WebSocket.OPEN) {
      socketRef.current.send(JSON.stringify({ delay }));
    }
  }, [delay]);

  const sourceStatus = snapshot?.connection?.status;
  const replaying = sourceStatus === "replay";
  const online = backend === "live" && (
    sourceStatus === "live" || sourceStatus === "connected" || replaying
  );
  const backendReady = backend === "live";
  const playbackReady = delay === 0 || snapshot?.playback?.ready === true;
  const visibleDrivers = useMemo(() => {
    const liveDrivers = Object.values(snapshot?.drivers ?? {});
    if (online) {
      return liveDrivers
        .map((driver) => {
          const fallback = drivers.find(
            (item) => item.number === driver.number || item.code === driver.code,
          );
          const parsedPosition = Number(driver.position);
          return {
            number: driver.number ?? fallback?.number ?? "—",
            code: driver.code ?? fallback?.code ?? "—",
            team: driver.team ?? fallback?.team ?? "",
            teamColor: driver.team_color ?? fallback?.teamColor ?? "#777777",
            gap: driver.gap ?? "—",
            interval: driver.interval ?? "—",
            lastLap: driver.last_lap ?? "—",
            bestLap: driver.best_lap ?? "—",
            tyre: driver.tyre ?? fallback?.tyre ?? "M",
            tyreAge: driver.tyre_age ?? 0,
            progress: driver.progress,
            position: Number.isFinite(parsedPosition) ? parsedPosition : undefined,
          } satisfies Driver;
        })
        .sort((a, b) => (a.position ?? 999) - (b.position ?? 999));
    }
    return drivers.map((driver, index) => ({
      ...driver,
      progress: ((driver.progress ?? 0) + tick * 0.006 - delay * 0.00002 - index * 0.0005 + 1) % 1,
    }));
  }, [delay, online, snapshot?.drivers, tick]);

  const active = visibleDrivers.find((driver) => driver.number === selected) ?? visibleDrivers[0] ?? drivers[0];
  const lap = snapshot?.session?.lap ?? 24;
  const totalLaps = snapshot?.session?.total_laps ?? 70;
  const latestControl = snapshot?.race_control?.at(-1);
  const trackStatus = snapshot?.session?.track_status ?? "WAITING";

  const adjustDelay = (amount: number) =>
    setDelay((value) => Math.min(120, Math.max(0, Math.round((value + amount) * 10) / 10)));

  return (
    <main className="dashboard-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">A</span>
          <div>
            <strong>APEX LIVE</strong>
            <small>UNOFFICIAL RACING DASHBOARD</small>
          </div>
        </div>
        <div className="session-title">
          <span className="round">ROUND 14</span>
          <strong>{snapshot?.session?.meeting ?? "HUNGARIAN GRAND PRIX"}</strong>
          <span>{snapshot?.session?.name ?? "WAITING"} · {snapshot?.session?.location ?? "HUNGARORING"}</span>
        </div>
        <div className="session-status">
          <span className="lap">LAP <b>{lap}</b> / {totalLaps}</span>
          <span className={`flag ${trackStatus.toLowerCase().includes("yellow") ? "" : "green"}`}>{trackStatus}</span>
          <span className={`connection ${online ? "online" : "demo"}`}>
            <i /> {replaying ? "LOCAL REPLAY" : online ? "LOCAL LIVE" : backendReady ? "LOCAL READY" : "DEMO FEED"}
          </span>
        </div>
      </header>

      <section className="timing-strip">
        <div><span>SESSION TIME</span><b>{snapshot?.session?.remaining ?? "—"}</b></div>
        <div><span>TRACK</span><b>{snapshot?.weather?.track_temp ? `${snapshot.weather.track_temp}°C` : "—"}</b></div>
        <div><span>AIR</span><b>{snapshot?.weather?.air_temp ? `${snapshot.weather.air_temp}°C` : "—"}</b></div>
        <div><span>RAIN</span><b>{snapshot?.weather?.rainfall ?? "—"}</b></div>
        <button className="sync-trigger" onClick={() => setSyncOpen((value) => !value)} aria-expanded={syncOpen}>
          <span>BROADCAST SYNC</span>
          <b>{delay.toFixed(1)}s</b>
          <i className={`buffer-dot ${playbackReady ? "" : "buffering"}`} /> {playbackReady ? "BUFFER HEALTHY" : `BUFFERING ${Math.floor(snapshot?.playback?.buffer_available_seconds ?? 0)}s`}
        </button>
      </section>

      {syncOpen && (
        <section className="sync-panel" aria-label="Broadcast sync controls">
          <div className="sync-heading">
            <div><span>SPOILER-SAFE PLAYBACK</span><strong>Broadcast sync</strong></div>
            <button onClick={() => setSyncOpen(false)} aria-label="Chiudi sincronizzazione">×</button>
          </div>
          <label>
            <span>Sorgente</span>
            <select defaultValue="sky"><option value="sky">Sky decoder</option><option value="skygo">Sky Go</option><option value="f1tv">F1 TV</option><option value="custom">Custom</option></select>
          </label>
          <div className="delay-readout"><span>Dashboard dietro al live</span><b>{delay.toFixed(1)}<small>s</small></b></div>
          <input aria-label="Delay broadcast" type="range" min="0" max="120" step="0.1" value={delay} onChange={(event) => setDelay(Number(event.target.value))} />
          <div className="sync-buttons">
            <button onClick={() => adjustDelay(-1)}>−1s</button>
            <button onClick={() => adjustDelay(-0.1)}>−0.1s</button>
            <button onClick={() => adjustDelay(0.1)}>+0.1s</button>
            <button onClick={() => adjustDelay(1)}>+1s</button>
          </div>
          <button className="sync-action" onClick={() => setDelay(30)}>SINCRONIZZA AL PROSSIMO GIRO</button>
          <button className="go-live" onClick={() => setDelay(0)}>VAI LIVE</button>
        </section>
      )}

      <div className="main-grid">
        <section className="track-card panel">
          <div className="panel-heading">
            <div><span>{online ? "ESTIMATED FROM PUBLIC MICROSECTORS" : "DEMO POSITION"}</span><h1>{snapshot?.session?.location ?? "HUNGARORING"}</h1></div>
            <div className="track-meta"><span>4.381 KM</span><span>14 TURNS</span></div>
          </div>
          <div className="track-stage">
            <svg viewBox="0 0 100 100" role="img" aria-label="Mappa tecnica del circuito con posizione dei piloti">
              <path className="track-shadow" d="M73 79 C59 92 34 87 23 71 C14 55 27 35 44 37 C55 38 45 24 56 16 C68 6 84 16 84 31 C85 45 70 49 72 59 C74 67 82 70 73 79" />
              <path className="track-line" d="M73 79 C59 92 34 87 23 71 C14 55 27 35 44 37 C55 38 45 24 56 16 C68 6 84 16 84 31 C85 45 70 49 72 59 C74 67 82 70 73 79" />
              <path className="sector sector-one" d="M73 79 C59 92 34 87 23 71 C17 62 19 50 26 43" />
              <path className="sector sector-two" d="M26 43 C32 36 40 36 44 37 C55 38 45 24 56 16 C63 10 71 11 77 16" />
              <path className="sector sector-three" d="M77 16 C87 24 84 39 78 46 C70 53 71 58 74 65 C78 72 79 75 73 79" />
              {visibleDrivers.filter((driver) => driver.progress !== undefined).map((driver) => {
                const [x, y] = pointFor(driver.progress ?? 0);
                const isActive = driver.number === selected;
                return (
                  <g key={driver.number} className={isActive ? "driver-marker active" : "driver-marker"} transform={`translate(${x} ${y})`} onClick={() => setSelected(driver.number)} role="button" tabIndex={0} aria-label={`Seleziona ${driver.code}`}>
                    <circle r={isActive ? 4.2 : 3.2} fill={driver.teamColor} />
                    <text y="1.2">{driver.code}</text>
                  </g>
                );
              })}
            </svg>
            {visibleDrivers.length > 0 && <div className="selected-driver">
              <span style={{ background: active.teamColor }} />
              <div><small>FOCUS DRIVER</small><strong>{active.code} <em>#{active.number}</em></strong></div>
              <div><small>LAST LAP</small><strong>{active.lastLap}</strong></div>
              <div><small>GAP</small><strong>{active.gap}</strong></div>
            </div>}
          </div>
          <div className="track-footer">
            <span><i className="s1" /> SECTOR 1</span><span><i className="s2" /> SECTOR 2</span><span><i className="s3" /> SECTOR 3</span>
            <span className="delayed">DISPLAY −{delay.toFixed(1)}s</span>
          </div>
        </section>

        <section className="leaderboard panel">
          <div className="panel-heading compact">
            <div><span>RACE ORDER</span><h2>LEADERBOARD</h2></div>
            <div className="legend"><span>GAP</span><span>INT</span><span>TYRE</span></div>
          </div>
          <div className="table-head"><span>POS</span><span>DRIVER</span><span>GAP</span><span>INT</span><span>LAST LAP</span><span>TYRE</span></div>
          <div className="driver-list">
            {visibleDrivers.length === 0 && (
              <div className="empty-state">
                <strong>{playbackReady ? "WAITING FOR TIMING" : "BUILDING SPOILER-SAFE BUFFER"}</strong>
                <span>{playbackReady ? "The public feed is connected; timing will appear with the next update." : `Playback starts when ${delay.toFixed(1)} seconds of history are available.`}</span>
              </div>
            )}
            {visibleDrivers.map((driver, index) => (
              <button key={driver.number} className={driver.number === selected ? "driver-row selected" : "driver-row"} onClick={() => setSelected(driver.number)}>
                <b className="position">{String(driver.position ?? index + 1).padStart(2, "0")}</b>
                <span className="driver-id"><i style={{ background: driver.teamColor }} /><strong>{driver.code}</strong><small>{driver.team}</small></span>
                <span className="gap">{driver.gap}</span>
                <span>{driver.interval}</span>
                <span>{driver.lastLap}</span>
                <span className="tyre-cell"><i className={`tyre ${tyreClass[driver.tyre]}`}>{driver.tyre}</i><small>{driver.tyreAge}L</small></span>
              </button>
            ))}
          </div>
        </section>
      </div>

      <footer className="race-control">
        <div className="control-title"><span>RACE CONTROL</span><strong>LIVE FEED</strong></div>
        <div className="message">
          <time>{latestControl?.timestamp?.slice(11, 19) ?? "—"}</time>
          <span className="message-type">{latestControl?.category ?? "WAITING"}</span>
          <p>{latestControl?.message ?? "In attesa del race control"}</p>
        </div>
        <div className="system-health">
          <span><i className={online ? "ok" : "warn"} /> {replaying ? "REPLAY CONNECTED" : online ? "COLLECTOR CONNECTED" : backendReady ? "SOURCE WAITING" : "DEMO MODE"}</span>
          <span><i className="recording" /> RECORDER {snapshot?.recorder?.active ? "ACTIVE" : "READY"}</span>
          <span>{snapshot?.connection?.message_count ?? 0} MSG</span>
        </div>
      </footer>
    </main>
  );
}
