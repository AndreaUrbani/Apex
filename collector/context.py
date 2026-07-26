from __future__ import annotations

import json
import math
import re
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests


JOLPICA_BASE_URL = "https://api.jolpi.ca/ergast/f1"
HISTORY_FRACTIONS = {"halfway": 0.5, "late": 0.75}


def normalized(value: Any) -> str:
    ascii_value = unicodedata.normalize("NFKD", str(value or "")).encode(
        "ascii",
        "ignore",
    ).decode("ascii")
    return re.sub(r"[^a-z0-9]+", "", ascii_value.lower())


def slug(value: Any) -> str:
    result = re.sub(r"[^a-z0-9]+", "-", normalized(value)).strip("-")
    return result or "unknown-circuit"


def get_races(payload: dict[str, Any]) -> list[dict[str, Any]]:
    return payload.get("MRData", {}).get("RaceTable", {}).get("Races", [])


def get_standings(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
    lists = (
        payload.get("MRData", {})
        .get("StandingsTable", {})
        .get("StandingsLists", [])
    )
    return (lists[0].get(key) or []) if lists else []


class RaceContextLoader:
    """Resolve circuit geometry and historical patterns from session metadata."""

    def __init__(
        self,
        catalog_path: Path,
        cache_dir: Path,
        sample_size: int = 15,
    ):
        self.catalog_path = catalog_path
        self.cache_dir = cache_dir
        self.sample_size = max(5, sample_size)
        self._features: list[dict[str, Any]] | None = None

    @staticmethod
    def signature(session: dict[str, Any]) -> str | None:
        identity = (
            session.get("circuit_key"),
            session.get("circuit_name"),
            session.get("location"),
            session.get("year"),
        )
        if not any(value not in (None, "") for value in identity[:3]):
            return None
        return "|".join(str(value or "") for value in identity)

    def base_context(self, session: dict[str, Any]) -> dict[str, Any]:
        try:
            feature = self._match_feature(session)
        except (OSError, json.JSONDecodeError) as error:
            return {
                "status": "unavailable",
                "reason": f"Circuit catalog unavailable: {error}",
                "circuit": {
                    "key": session.get("circuit_key"),
                    "name": session.get("circuit_name"),
                    "location": session.get("location"),
                },
                "history": {"status": "loading"},
                "championship": {"status": "loading"},
            }
        circuit_name = session.get("circuit_name")
        location = session.get("location")
        if not feature:
            return {
                "status": "unavailable",
                "reason": "No matching circuit geometry in the local catalog",
                "circuit": {
                    "key": session.get("circuit_key"),
                    "name": circuit_name,
                    "location": location,
                },
                "history": {"status": "loading"},
                "championship": {"status": "loading"},
            }

        properties = feature.get("properties") or {}
        points = self._project_geometry(feature.get("geometry") or {})
        if len(points) < 3:
            return {
                "status": "unavailable",
                "reason": "Matched circuit geometry is invalid",
                "circuit": {
                    "key": session.get("circuit_key"),
                    "name": circuit_name or properties.get("Name"),
                    "location": location or properties.get("Location"),
                },
                "history": {"status": "loading"},
                "championship": {"status": "loading"},
            }
        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        return {
            "status": "ready",
            "reason": None,
            "circuit": {
                "key": session.get("circuit_key"),
                "name": circuit_name or properties.get("Name"),
                "location": location or properties.get("Location"),
                "length_m": properties.get("length"),
                "opened": properties.get("opened"),
                "first_gp": properties.get("firstgp"),
                "points": points,
                "bounds": {
                    "min_x": min(xs),
                    "max_x": max(xs),
                    "min_y": min(ys),
                    "max_y": max(ys),
                },
                "source": {
                    "name": "bacinger/f1-circuits",
                    "license": "MIT",
                    "url": "https://github.com/bacinger/f1-circuits",
                },
            },
            "history": {"status": "loading"},
            "championship": {"status": "loading"},
        }

    def load_history(
        self,
        session_info: dict[str, Any],
        circuit: dict[str, Any],
    ) -> dict[str, Any]:
        season = self._positive_int(session_info.get("year"))
        cache_key = slug(circuit.get("name") or circuit.get("location"))
        cache_path = self.cache_dir / f"{cache_key}.json"
        cached = self._read_cache(cache_path)
        if cached and (
            season is None or cached.get("generated_for_season") == season
        ):
            return cached

        http = requests.Session()
        http.headers.update({"User-Agent": "ApexLive-RaceContext/1.0"})
        circuit_id = self._resolve_jolpica_circuit(http, circuit)
        if not circuit_id:
            return {
                "status": "unavailable",
                "reason": "Circuit not found in the historical API",
            }
        history = self._build_history(http, circuit_id, circuit, season)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(
            json.dumps(history, indent=2) + "\n",
            encoding="utf-8",
        )
        return history

    def load_championship(
        self,
        session_info: dict[str, Any],
        circuit: dict[str, Any],
    ) -> dict[str, Any]:
        season = self._positive_int(session_info.get("year"))
        if season is None:
            return {
                "status": "unavailable",
                "reason": "Season is unavailable in the live session metadata",
            }

        http = requests.Session()
        http.headers.update({"User-Agent": "ApexLive-Championship/1.0"})
        circuit_id = self._resolve_jolpica_circuit(http, circuit)
        if not circuit_id:
            return {
                "status": "unavailable",
                "reason": "Current circuit is unavailable in the standings API",
            }

        schedule = get_races(
            self._fetch_json(http, f"{season}.json", limit=100)
        )
        current_race = next(
            (
                race
                for race in schedule
                if (race.get("Circuit") or {}).get("circuitId") == circuit_id
            ),
            None,
        )
        current_round = self._positive_int(
            (current_race or {}).get("round")
        )
        if current_round is None:
            return {
                "status": "unavailable",
                "reason": "Current Grand Prix round could not be resolved",
            }

        baseline_round = max(0, current_round - 1)
        cache_path = (
            self.cache_dir
            / f"championship-{season}-before-round-{current_round}.json"
        )
        cached = self._read_cache(cache_path)
        if (
            cached
            and cached.get("season") == season
            and cached.get("round") == current_round
        ):
            return cached

        if baseline_round == 0:
            driver_rows: list[dict[str, Any]] = []
            constructor_rows: list[dict[str, Any]] = []
        else:
            driver_rows = get_standings(
                self._fetch_json(
                    http,
                    f"{season}/{baseline_round}/driverstandings.json",
                    limit=100,
                ),
                "DriverStandings",
            )
            constructor_rows = get_standings(
                self._fetch_json(
                    http,
                    f"{season}/{baseline_round}/constructorstandings.json",
                    limit=100,
                ),
                "ConstructorStandings",
            )

        drivers = []
        for row in driver_rows:
            driver = row.get("Driver") or {}
            constructor = (row.get("Constructors") or [{}])[0]
            drivers.append(
                {
                    "position": self._positive_int(row.get("position")),
                    "points": float(row.get("points") or 0),
                    "wins": int(row.get("wins") or 0),
                    "driver_id": driver.get("driverId"),
                    "number": driver.get("permanentNumber"),
                    "code": driver.get("code"),
                    "name": " ".join(
                        value
                        for value in (
                            driver.get("givenName"),
                            driver.get("familyName"),
                        )
                        if value
                    ),
                    "constructor_id": constructor.get("constructorId"),
                    "constructor_name": constructor.get("name"),
                }
            )

        constructors = []
        for row in constructor_rows:
            constructor = row.get("Constructor") or {}
            constructors.append(
                {
                    "position": self._positive_int(row.get("position")),
                    "points": float(row.get("points") or 0),
                    "wins": int(row.get("wins") or 0),
                    "constructor_id": constructor.get("constructorId"),
                    "name": constructor.get("name"),
                }
            )

        result = {
            "status": "ready",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "season": season,
            "round": current_round,
            "baseline_round": baseline_round,
            "source": {
                "name": "Jolpica F1",
                "url": "https://api.jolpi.ca/ergast/f1/",
            },
            "points_system": [25, 18, 15, 12, 10, 8, 6, 4, 2, 1],
            "drivers": drivers,
            "constructors": constructors,
        }
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(
            json.dumps(result, indent=2) + "\n",
            encoding="utf-8",
        )
        return result

    def _load_features(self) -> list[dict[str, Any]]:
        if self._features is not None:
            return self._features
        payload = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        self._features = payload.get("features") or []
        return self._features

    def _match_feature(
        self,
        session: dict[str, Any],
    ) -> dict[str, Any] | None:
        target_name = normalized(session.get("circuit_name"))
        target_location = normalized(session.get("location"))
        best: tuple[int, dict[str, Any]] | None = None
        for feature in self._load_features():
            properties = feature.get("properties") or {}
            feature_name = normalized(properties.get("Name"))
            feature_location = normalized(properties.get("Location"))
            score = 0
            if target_name and target_name == feature_name:
                score = 100
            elif target_location and target_location == feature_location:
                score = 90
            elif target_name and (
                target_name in feature_name or feature_name in target_name
            ):
                score = 80
            elif target_location and (
                target_location in feature_location
                or feature_location in target_location
            ):
                score = 70
            if score and (best is None or score > best[0]):
                best = (score, feature)
        return best[1] if best else None

    @staticmethod
    def _project_geometry(geometry: dict[str, Any]) -> list[list[float]]:
        coordinates = geometry.get("coordinates") or []
        if geometry.get("type") == "MultiLineString":
            coordinates = max(coordinates, key=len, default=[])
        if not coordinates:
            return []
        longitude_origin = sum(point[0] for point in coordinates) / len(coordinates)
        latitude_origin = sum(point[1] for point in coordinates) / len(coordinates)
        longitude_scale = 111_320 * math.cos(math.radians(latitude_origin))
        latitude_scale = 110_540
        return [
            [
                round((point[0] - longitude_origin) * longitude_scale, 2),
                round((latitude_origin - point[1]) * latitude_scale, 2),
            ]
            for point in coordinates
        ]

    def _resolve_jolpica_circuit(
        self,
        http: requests.Session,
        circuit: dict[str, Any],
    ) -> str | None:
        payload = self._fetch_json(http, "circuits.json", limit=200)
        candidates = (
            payload.get("MRData", {})
            .get("CircuitTable", {})
            .get("Circuits", [])
        )
        target_name = normalized(circuit.get("name"))
        target_location = normalized(circuit.get("location"))
        best: tuple[int, str] | None = None
        for candidate in candidates:
            candidate_name = normalized(candidate.get("circuitName"))
            candidate_location = normalized(
                (candidate.get("Location") or {}).get("locality")
            )
            score = 0
            if target_name and target_name == candidate_name:
                score = 100
            elif target_location and target_location == candidate_location:
                score = 90
            elif target_name and (
                target_name in candidate_name or candidate_name in target_name
            ):
                score = 80
            if score and (best is None or score > best[0]):
                best = (score, candidate["circuitId"])
        return best[1] if best else None

    def _build_history(
        self,
        http: requests.Session,
        circuit_id: str,
        circuit: dict[str, Any],
        season: int | None,
    ) -> dict[str, Any]:
        winner_races = get_races(
            self._fetch_json(
                http,
                f"circuits/{circuit_id}/results/1.json",
                limit=200,
            )
        )
        winner_races.sort(key=lambda race: int(race["season"]), reverse=True)
        selected = winner_races[: self.sample_size]
        records: list[dict[str, Any]] = []
        for race in selected:
            result = (race.get("Results") or [{}])[0]
            winner = result.get("Driver") or {}
            total_laps = self._positive_int(result.get("laps")) or 0
            record = {
                "year": int(race["season"]),
                "round": int(race["round"]),
                "winner_id": winner.get("driverId"),
                "winner_name": " ".join(
                    value
                    for value in (
                        winner.get("givenName"),
                        winner.get("familyName"),
                    )
                    if value
                ),
                "winner_grid": self._positive_int(result.get("grid")) or 0,
                "total_laps": total_laps,
                "leaders": {},
            }
            for label, fraction in HISTORY_FRACTIONS.items():
                checkpoint = max(1, round(total_laps * fraction))
                lap_races = get_races(
                    self._fetch_json(
                        http,
                        f"{race['season']}/{race['round']}/laps/{checkpoint}.json",
                    )
                )
                laps = (lap_races[0].get("Laps") or []) if lap_races else []
                timings = (laps[0].get("Timings") or []) if laps else []
                leader = next(
                    (
                        timing
                        for timing in timings
                        if timing.get("position") == "1"
                    ),
                    None,
                )
                record["leaders"][label] = leader.get("driverId") if leader else None
            records.append(record)

        if not records:
            return {
                "status": "unavailable",
                "reason": "Historical API returned no races for this circuit",
            }

        conversions: dict[str, Any] = {}
        for label, fraction in HISTORY_FRACTIONS.items():
            samples = [record for record in records if record["leaders"].get(label)]
            wins = sum(
                record["leaders"][label] == record["winner_id"]
                for record in samples
            )
            conversions[label] = {
                "fraction": fraction,
                "wins": wins,
                "sample": len(samples),
                "percentage": round(wins / len(samples) * 100) if samples else None,
            }
        pole_wins = sum(record["winner_grid"] == 1 for record in records)
        grids = [record["winner_grid"] for record in records if record["winner_grid"]]
        winners = Counter(
            record["winner_name"] or record["winner_id"] for record in records
        )
        top_name, top_wins = winners.most_common(1)[0]
        years = [record["year"] for record in records]
        return {
            "status": "ready",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "generated_for_season": season,
            "source": {
                "name": "Jolpica F1",
                "url": "https://api.jolpi.ca/ergast/f1/",
            },
            "circuit_id": circuit_id,
            "circuit_name": circuit.get("name"),
            "period": {
                "from": min(years),
                "to": max(years),
                "races": len(records),
            },
            "aggregates": {
                "pole_wins": {
                    "wins": pole_wins,
                    "sample": len(records),
                    "percentage": round(pole_wins / len(records) * 100),
                },
                "average_winner_grid": (
                    round(sum(grids) / len(grids), 1) if grids else None
                ),
                "most_successful_winner": {
                    "name": top_name,
                    "wins": top_wins,
                },
                "leader_conversion": conversions,
            },
            "races": records,
        }

    @staticmethod
    def _read_cache(path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    @staticmethod
    def _positive_int(value: Any) -> int | None:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None

    @staticmethod
    def _fetch_json(
        http: requests.Session,
        path: str,
        *,
        limit: int = 100,
    ) -> dict[str, Any]:
        response: requests.Response | None = None
        for attempt in range(4):
            response = http.get(
                f"{JOLPICA_BASE_URL}/{path}",
                params={"limit": limit},
                timeout=30,
            )
            if response.status_code != 429:
                response.raise_for_status()
                time.sleep(0.35)
                return response.json()
            retry_after = float(
                response.headers.get("Retry-After") or 2 ** attempt
            )
            time.sleep(min(12, retry_after))
        if response is not None:
            response.raise_for_status()
        raise RuntimeError("Historical API request failed")
