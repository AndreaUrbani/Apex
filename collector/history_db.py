from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import sqlite3
import tempfile
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests


JOLPICA_DUMPS_URL = "https://api.jolpi.ca/data/dumps/download/"
DEFAULT_SOURCE_NAME = "Jolpica F1 delayed CSV database dump"


def _identifier(value: str) -> str:
    result = re.sub(r"[^a-zA-Z0-9_]+", "_", value.strip()).strip("_")
    if not result or result[0].isdigit():
        result = f"field_{result}"
    return result.lower()


def _quoted(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _normalized(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


class Formula1HistoryDatabase:
    """Portable SQLite mirror of the Jolpica F1 project CSV dump."""

    def __init__(
        self,
        path: Path,
        *,
        start_year: int = 2000,
        dumps_url: str = JOLPICA_DUMPS_URL,
    ):
        self.path = path
        self.start_year = max(1950, start_year)
        self.dumps_url = dumps_url
        self._sync_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._state: dict[str, Any] = {
            "status": "not_initialized",
            "syncing": False,
            "last_error": None,
        }

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._state_lock:
            self._state["status"] = "ready" if self.path.exists() else "missing"

    def sync(self, *, force: bool = False) -> dict[str, Any]:
        if not self._sync_lock.acquire(blocking=False):
            return self.status()
        try:
            self.initialize()
            self._set_state(status="syncing", syncing=True, last_error=None)
            metadata = self._fetch_dump_metadata()
            dump = (metadata.get("delayed_dumps") or {}).get("csv")
            if not isinstance(dump, dict) or not dump.get("download_url"):
                raise RuntimeError("Jolpica did not publish a delayed CSV dump")

            current_hash = self._metadata_value("source_hash")
            if (
                not force
                and self.path.exists()
                and current_hash
                and current_hash == dump.get("file_hash")
            ):
                self._set_state(status="ready", syncing=False, last_error=None)
                return self.status()

            with tempfile.TemporaryDirectory(prefix="apex-f1-history-") as directory:
                archive_path = Path(directory) / "jolpica-f1.csv.zip"
                self._download_dump(
                    str(dump["download_url"]),
                    archive_path,
                    expected_hash=str(dump.get("file_hash") or ""),
                )
                self.import_dump(
                    archive_path,
                    source_metadata={
                        "source_name": DEFAULT_SOURCE_NAME,
                        "source_url": str(dump["download_url"]),
                        "source_hash": str(dump.get("file_hash") or ""),
                        "source_uploaded_at": str(dump.get("uploaded_at") or ""),
                        "source_delay_days": str(metadata.get("delay_days") or ""),
                    },
                )
            self._set_state(status="ready", syncing=False, last_error=None)
        except Exception as error:
            self._set_state(
                status="ready_with_sync_error" if self.path.exists() else "unavailable",
                syncing=False,
                last_error=f"{type(error).__name__}: {error}",
            )
        finally:
            self._sync_lock.release()
        return self.status()

    def import_dump(
        self,
        archive_path: Path,
        *,
        source_metadata: dict[str, str] | None = None,
    ) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self.path.with_suffix(self.path.suffix + ".building")
        if temporary_path.exists():
            temporary_path.unlink()

        connection = sqlite3.connect(temporary_path)
        try:
            connection.execute("PRAGMA journal_mode=OFF")
            connection.execute("PRAGMA synchronous=OFF")
            connection.execute("PRAGMA temp_store=MEMORY")
            connection.execute(
                """
                CREATE TABLE apex_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            with zipfile.ZipFile(archive_path) as archive:
                csv_names = sorted(
                    name
                    for name in archive.namelist()
                    if name.lower().endswith(".csv")
                )
                if not csv_names:
                    raise ValueError("The Jolpica archive contains no CSV files")
                for name in csv_names:
                    self._import_csv(connection, archive, name)

            self._create_indexes(connection)
            metadata = {
                "schema_version": "1",
                "imported_at": datetime.now(timezone.utc).isoformat(),
                "statistics_start_year": str(self.start_year),
                **(source_metadata or {}),
            }
            connection.executemany(
                "INSERT INTO apex_metadata (key, value) VALUES (?, ?)",
                metadata.items(),
            )
            integrity = connection.execute("PRAGMA integrity_check").fetchone()
            if not integrity or integrity[0] != "ok":
                raise RuntimeError(f"SQLite integrity check failed: {integrity}")
            connection.commit()
        except Exception:
            connection.close()
            if temporary_path.exists():
                temporary_path.unlink()
            raise
        else:
            connection.close()
            os.replace(temporary_path, self.path)

    def status(self) -> dict[str, Any]:
        with self._state_lock:
            runtime = dict(self._state)
        summary = {
            "path": str(self.path.resolve()),
            "exists": self.path.exists(),
            "statistics_start_year": self.start_year,
            "source": DEFAULT_SOURCE_NAME,
        }
        if not self.path.exists():
            return {**runtime, **summary}
        try:
            with self._connect() as connection:
                metadata = dict(
                    connection.execute(
                        "SELECT key, value FROM apex_metadata"
                    ).fetchall()
                )
                season_range = connection.execute(
                    """
                    SELECT
                        MIN(CAST(year AS INTEGER)),
                        MAX(CAST(year AS INTEGER)),
                        COUNT(*)
                    FROM formula_one_season
                    """
                ).fetchone()
                tables = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM sqlite_master
                    WHERE type = 'table' AND name LIKE 'formula_one_%'
                    """
                ).fetchone()[0]
                race_entries = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM formula_one_sessionentry entry
                    JOIN formula_one_session session
                        ON session.id = entry.session_id
                    JOIN formula_one_round round
                        ON round.id = session.round_id
                    JOIN formula_one_season season
                        ON season.id = round.season_id
                    WHERE session.type = 'R'
                      AND CAST(season.year AS INTEGER) >= ?
                    """,
                    (self.start_year,),
                ).fetchone()[0]
            summary.update(
                {
                    "status": (
                        runtime["status"]
                        if runtime["status"] != "not_initialized"
                        else "ready"
                    ),
                    "tables": tables,
                    "season_from": season_range[0],
                    "season_to": season_range[1],
                    "seasons": season_range[2],
                    "race_results_since_start_year": race_entries,
                    "metadata": metadata,
                }
            )
        except (sqlite3.Error, KeyError) as error:
            summary.update(
                status="invalid",
                last_error=f"{type(error).__name__}: {error}",
            )
        return {**runtime, **summary}

    def circuit_statistics(
        self,
        circuit: str,
        *,
        since: int | None = None,
    ) -> dict[str, Any]:
        start_year = max(1950, since or self.start_year)
        circuit_row = self._resolve_circuit(circuit)
        if not circuit_row:
            raise KeyError(f"Circuit not found: {circuit}")
        circuit_id, reference, name, locality, country = circuit_row
        params = (circuit_id, start_year)
        with self._connect() as connection:
            summary = connection.execute(
                """
                SELECT
                    COUNT(DISTINCT round.id) AS races,
                    ROUND(AVG(
                        CASE
                            WHEN CAST(entry.grid AS INTEGER) > 0
                            THEN CAST(entry.grid AS REAL)
                        END
                    ), 2) AS average_winner_grid,
                    SUM(
                        CASE WHEN CAST(entry.grid AS INTEGER) = 1 THEN 1 ELSE 0 END
                    ) AS pole_wins
                FROM formula_one_sessionentry entry
                JOIN formula_one_session session
                    ON session.id = entry.session_id
                JOIN formula_one_round round
                    ON round.id = session.round_id
                JOIN formula_one_season season
                    ON season.id = round.season_id
                WHERE round.circuit_id = ?
                  AND CAST(season.year AS INTEGER) >= ?
                  AND session.type = 'R'
                  AND CAST(entry.position AS INTEGER) = 1
                """,
                params,
            ).fetchone()
            winners = self._rows(
                connection.execute(
                    """
                    SELECT
                        driver.reference,
                        driver.forename || ' ' || driver.surname AS name,
                        COUNT(*) AS wins
                    FROM formula_one_sessionentry entry
                    JOIN formula_one_session session
                        ON session.id = entry.session_id
                    JOIN formula_one_round round
                        ON round.id = session.round_id
                    JOIN formula_one_season season
                        ON season.id = round.season_id
                    JOIN formula_one_roundentry round_entry
                        ON round_entry.id = entry.round_entry_id
                    JOIN formula_one_teamdriver team_driver
                        ON team_driver.id = round_entry.team_driver_id
                    JOIN formula_one_driver driver
                        ON driver.id = team_driver.driver_id
                    WHERE round.circuit_id = ?
                      AND CAST(season.year AS INTEGER) >= ?
                      AND session.type = 'R'
                      AND CAST(entry.position AS INTEGER) = 1
                    GROUP BY driver.id
                    ORDER BY wins DESC, name ASC
                    LIMIT 8
                    """,
                    params,
                )
            )
            teams = self._rows(
                connection.execute(
                    """
                    SELECT team.reference, team.name, COUNT(*) AS wins
                    FROM formula_one_sessionentry entry
                    JOIN formula_one_session session
                        ON session.id = entry.session_id
                    JOIN formula_one_round round
                        ON round.id = session.round_id
                    JOIN formula_one_season season
                        ON season.id = round.season_id
                    JOIN formula_one_roundentry round_entry
                        ON round_entry.id = entry.round_entry_id
                    JOIN formula_one_teamdriver team_driver
                        ON team_driver.id = round_entry.team_driver_id
                    JOIN formula_one_team team
                        ON team.id = team_driver.team_id
                    WHERE round.circuit_id = ?
                      AND CAST(season.year AS INTEGER) >= ?
                      AND session.type = 'R'
                      AND CAST(entry.position AS INTEGER) = 1
                    GROUP BY team.id
                    ORDER BY wins DESC, team.name ASC
                    LIMIT 8
                    """,
                    params,
                )
            )
            pit_summary = connection.execute(
                """
                SELECT
                    COUNT(*) AS stops,
                    ROUND(AVG(
                        CAST(substr(pit.duration, 7) AS REAL)
                        + 60 * CAST(substr(pit.duration, 4, 2) AS INTEGER)
                        + 3600 * CAST(substr(pit.duration, 1, 2) AS INTEGER)
                    ), 3) AS average_seconds
                FROM formula_one_pitstop pit
                JOIN formula_one_sessionentry entry
                    ON entry.id = pit.session_entry_id
                JOIN formula_one_session session
                    ON session.id = entry.session_id
                JOIN formula_one_round round
                    ON round.id = session.round_id
                JOIN formula_one_season season
                    ON season.id = round.season_id
                WHERE round.circuit_id = ?
                  AND CAST(season.year AS INTEGER) >= ?
                  AND session.type = 'R'
                  AND pit.duration IS NOT NULL
                  AND pit.duration != ''
                """,
                params,
            ).fetchone()
        races = int(summary[0] or 0)
        pole_wins = int(summary[2] or 0)
        return {
            "status": "ready",
            "source": DEFAULT_SOURCE_NAME,
            "since": start_year,
            "circuit": {
                "reference": reference,
                "name": name,
                "locality": locality,
                "country": country,
            },
            "races": races,
            "average_winner_grid": summary[1],
            "pole_wins": {
                "wins": pole_wins,
                "percentage": round((pole_wins / races) * 100) if races else 0,
            },
            "top_driver_winners": winners,
            "top_team_winners": teams,
            "pit_stops": {
                "sample": int(pit_summary[0] or 0),
                "average_seconds": pit_summary[1],
            },
        }

    def driver_statistics(
        self,
        driver: str,
        *,
        since: int | None = None,
    ) -> dict[str, Any]:
        start_year = max(1950, since or self.start_year)
        driver_row = self._resolve_driver(driver)
        if not driver_row:
            raise KeyError(f"Driver not found: {driver}")
        driver_id, reference, abbreviation, forename, surname, country_code = driver_row
        with self._connect() as connection:
            result = connection.execute(
                """
                SELECT
                    COUNT(*) AS starts,
                    SUM(CASE WHEN CAST(entry.position AS INTEGER) = 1 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN CAST(entry.position AS INTEGER) BETWEEN 1 AND 3 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN CAST(entry.grid AS INTEGER) = 1 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN CAST(entry.fastest_lap_rank AS INTEGER) = 1 THEN 1 ELSE 0 END),
                    ROUND(SUM(CAST(COALESCE(NULLIF(entry.points, ''), '0') AS REAL)), 2),
                    MIN(CAST(season.year AS INTEGER)),
                    MAX(CAST(season.year AS INTEGER))
                FROM formula_one_sessionentry entry
                JOIN formula_one_session session
                    ON session.id = entry.session_id
                JOIN formula_one_round round
                    ON round.id = session.round_id
                JOIN formula_one_season season
                    ON season.id = round.season_id
                JOIN formula_one_roundentry round_entry
                    ON round_entry.id = entry.round_entry_id
                JOIN formula_one_teamdriver team_driver
                    ON team_driver.id = round_entry.team_driver_id
                WHERE team_driver.driver_id = ?
                  AND CAST(season.year AS INTEGER) >= ?
                  AND session.type = 'R'
                """,
                (driver_id, start_year),
            ).fetchone()
            circuit_wins = self._rows(
                connection.execute(
                    """
                    SELECT circuit.reference, circuit.name, COUNT(*) AS wins
                    FROM formula_one_sessionentry entry
                    JOIN formula_one_session session
                        ON session.id = entry.session_id
                    JOIN formula_one_round round
                        ON round.id = session.round_id
                    JOIN formula_one_season season
                        ON season.id = round.season_id
                    JOIN formula_one_circuit circuit
                        ON circuit.id = round.circuit_id
                    JOIN formula_one_roundentry round_entry
                        ON round_entry.id = entry.round_entry_id
                    JOIN formula_one_teamdriver team_driver
                        ON team_driver.id = round_entry.team_driver_id
                    WHERE team_driver.driver_id = ?
                      AND CAST(season.year AS INTEGER) >= ?
                      AND session.type = 'R'
                      AND CAST(entry.position AS INTEGER) = 1
                    GROUP BY circuit.id
                    ORDER BY wins DESC, circuit.name ASC
                    LIMIT 8
                    """,
                    (driver_id, start_year),
                )
            )
        return {
            "status": "ready",
            "source": DEFAULT_SOURCE_NAME,
            "since": start_year,
            "driver": {
                "reference": reference,
                "code": abbreviation,
                "name": f"{forename} {surname}".strip(),
                "country_code": country_code,
            },
            "starts": int(result[0] or 0),
            "wins": int(result[1] or 0),
            "podiums": int(result[2] or 0),
            "poles": int(result[3] or 0),
            "fastest_laps": int(result[4] or 0),
            "points": float(result[5] or 0),
            "first_season": result[6],
            "last_season": result[7],
            "top_winning_circuits": circuit_wins,
        }

    def current_circuit_statistics(
        self,
        circuit_name: str | None,
        *,
        since: int | None = None,
    ) -> dict[str, Any]:
        if not circuit_name:
            raise KeyError("The live session has no circuit name")
        return self.circuit_statistics(circuit_name, since=since)

    def _fetch_dump_metadata(self) -> dict[str, Any]:
        response = requests.get(
            self.dumps_url,
            headers={"User-Agent": "ApexLive-HistoryDatabase/1.0"},
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Invalid Jolpica dump metadata response")
        return payload

    @staticmethod
    def _download_dump(
        url: str,
        destination: Path,
        *,
        expected_hash: str,
    ) -> None:
        digest = hashlib.sha256()
        with requests.get(
            url,
            headers={"User-Agent": "ApexLive-HistoryDatabase/1.0"},
            timeout=(20, 120),
            stream=True,
        ) as response:
            response.raise_for_status()
            with destination.open("wb") as output:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        output.write(chunk)
                        digest.update(chunk)
        if expected_hash and digest.hexdigest() != expected_hash:
            destination.unlink(missing_ok=True)
            raise ValueError("Jolpica dump SHA256 does not match metadata")

    @staticmethod
    def _import_csv(
        connection: sqlite3.Connection,
        archive: zipfile.ZipFile,
        name: str,
    ) -> None:
        table = _identifier(Path(name).stem)
        with archive.open(name) as binary:
            text = io.TextIOWrapper(binary, encoding="utf-8-sig", newline="")
            reader = csv.reader(text)
            raw_headers = next(reader, None)
            if not raw_headers:
                return
            headers = [_identifier(header) for header in raw_headers]
            if len(headers) != len(set(headers)):
                raise ValueError(f"Duplicate normalized headers in {name}")
            columns_sql = ", ".join(f"{_quoted(column)} TEXT" for column in headers)
            connection.execute(
                f"CREATE TABLE {_quoted(table)} ({columns_sql})"
            )
            placeholders = ", ".join("?" for _ in headers)
            insert_sql = (
                f"INSERT INTO {_quoted(table)} "
                f"VALUES ({placeholders})"
            )
            batch: list[list[str | None]] = []
            for row in reader:
                normalized_row: list[str | None] = [
                    value if value != "" else None for value in row
                ]
                if len(normalized_row) < len(headers):
                    normalized_row.extend(
                        [None] * (len(headers) - len(normalized_row))
                    )
                batch.append(normalized_row[: len(headers)])
                if len(batch) >= 5000:
                    connection.executemany(insert_sql, batch)
                    batch.clear()
            if batch:
                connection.executemany(insert_sql, batch)
            connection.commit()

    @staticmethod
    def _create_indexes(connection: sqlite3.Connection) -> None:
        candidates = {
            "formula_one_season": (("id",), ("year",)),
            "formula_one_circuit": (("id",), ("reference",), ("name",)),
            "formula_one_driver": (("id",), ("reference",), ("abbreviation",)),
            "formula_one_team": (("id",), ("reference",)),
            "formula_one_round": (
                ("id",),
                ("season_id",),
                ("circuit_id",),
                ("season_id", "number"),
            ),
            "formula_one_session": (("id",), ("round_id",), ("type",)),
            "formula_one_teamdriver": (
                ("id",),
                ("driver_id",),
                ("team_id",),
                ("season_id",),
            ),
            "formula_one_roundentry": (
                ("id",),
                ("round_id",),
                ("team_driver_id",),
            ),
            "formula_one_sessionentry": (
                ("id",),
                ("session_id",),
                ("round_entry_id",),
                ("position",),
            ),
            "formula_one_lap": (("session_entry_id",),),
            "formula_one_pitstop": (("session_entry_id",),),
            "formula_one_driverchampionship": (
                ("driver_id",),
                ("year",),
                ("season_id",),
            ),
            "formula_one_teamchampionship": (
                ("team_id",),
                ("year",),
                ("season_id",),
            ),
        }
        existing_tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        for table, groups in candidates.items():
            if table not in existing_tables:
                continue
            columns = {
                row[1]
                for row in connection.execute(
                    f"PRAGMA table_info({_quoted(table)})"
                )
            }
            for group in groups:
                if not set(group).issubset(columns):
                    continue
                suffix = "_".join(group)
                name = _identifier(f"{table}_{suffix}_idx")
                column_sql = ", ".join(_quoted(column) for column in group)
                connection.execute(
                    f"CREATE INDEX {_quoted(name)} "
                    f"ON {_quoted(table)} ({column_sql})"
                )
        connection.commit()

    def _resolve_circuit(
        self,
        target: str,
    ) -> tuple[str, str, str, str | None, str | None] | None:
        normalized_target = _normalized(target)
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, reference, name, locality, country
                FROM formula_one_circuit
                """
            ).fetchall()
        exact = [
            row
            for row in rows
            if normalized_target in {
                _normalized(row[1]),
                _normalized(row[2]),
                _normalized(row[3]),
            }
        ]
        if exact:
            return exact[0]
        partial = [
            row
            for row in rows
            if normalized_target
            and (
                normalized_target in _normalized(row[2])
                or _normalized(row[2]) in normalized_target
            )
        ]
        return partial[0] if len(partial) == 1 else None

    def _resolve_driver(
        self,
        target: str,
    ) -> tuple[str, str, str | None, str, str, str | None] | None:
        normalized_target = _normalized(target)
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, reference, abbreviation, forename, surname, country_code
                FROM formula_one_driver
                """
            ).fetchall()
        matches = [
            row
            for row in rows
            if normalized_target in {
                _normalized(row[1]),
                _normalized(row[2]),
                _normalized(f"{row[3]} {row[4]}"),
            }
        ]
        return matches[0] if matches else None

    def _metadata_value(self, key: str) -> str | None:
        if not self.path.exists():
            return None
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT value FROM apex_metadata WHERE key = ?",
                    (key,),
                ).fetchone()
            return str(row[0]) if row else None
        except sqlite3.Error:
            return None

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            f"file:{self.path.resolve()}?mode=ro",
            uri=True,
            timeout=10,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        return connection

    @staticmethod
    def _rows(cursor: sqlite3.Cursor) -> list[dict[str, Any]]:
        columns = [item[0] for item in cursor.description or []]
        return [dict(zip(columns, row, strict=False)) for row in cursor.fetchall()]

    def _set_state(self, **values: Any) -> None:
        with self._state_lock:
            self._state.update(values)
