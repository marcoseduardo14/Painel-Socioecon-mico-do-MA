"""Persistência, linhagem e auditoria de coletas."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path
import pandas as pd

class Database:
    def __init__(self, path: Path): self.path = path
    @contextmanager
    def connection(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try: yield conn; conn.commit()
        finally: conn.close()
    def initialize(self):
        with self.connection() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS collection_runs (id INTEGER PRIMARY KEY, source TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT, status TEXT NOT NULL, detail TEXT);
            CREATE TABLE IF NOT EXISTS collection_checkpoints (source_key TEXT PRIMARY KEY, resource_id TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS observations (id INTEGER PRIMARY KEY, indicator_id TEXT NOT NULL, municipality TEXT NOT NULL DEFAULT 'Maranhão', municipality_code TEXT, reference_date TEXT NOT NULL, value REAL NOT NULL, source_url TEXT NOT NULL, collected_at TEXT NOT NULL, run_id INTEGER, UNIQUE(indicator_id, municipality, reference_date), FOREIGN KEY(run_id) REFERENCES collection_runs(id));
            """)
            columns = {row["name"] for row in c.execute("PRAGMA table_info(observations)")}
            if "municipality_code" not in columns:
                c.execute("ALTER TABLE observations ADD COLUMN municipality_code TEXT")
            c.execute("CREATE INDEX IF NOT EXISTS idx_observations_municipality_code ON observations(municipality, municipality_code)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_observations_reference_date ON observations(reference_date)")
    def collection_checkpoint(self, source_key):
        with self.connection() as c:
            row = c.execute(
                "SELECT resource_id FROM collection_checkpoints WHERE source_key=?",
                (source_key,),
            ).fetchone()
        return row["resource_id"] if row else None
    def set_collection_checkpoint(self, source_key, resource_id):
        with self.connection() as c:
            c.execute(
                "INSERT INTO collection_checkpoints(source_key,resource_id,updated_at) "
                "VALUES (?,?,datetime('now')) "
                "ON CONFLICT(source_key) DO UPDATE SET "
                "resource_id=excluded.resource_id,updated_at=excluded.updated_at",
                (source_key, resource_id),
            )
    def start_run(self, source):
        with self.connection() as c:
            cur=c.execute("INSERT INTO collection_runs(source,started_at,status) VALUES (?,datetime('now'),'running')", (source,)); return cur.lastrowid
    def finish_run(self, run_id, status, detail=""):
        with self.connection() as c: c.execute("UPDATE collection_runs SET ended_at=datetime('now'),status=?,detail=? WHERE id=?", (status,detail,run_id))
    def upsert(self, indicator_id, date, value, source_url, run_id, municipality="Maranhão", municipality_code=None):
        self.upsert_many([{
            "indicator_id": indicator_id, "date": date, "value": value, "source_url": source_url,
            "run_id": run_id, "municipality": municipality, "municipality_code": municipality_code,
        }])
    def upsert_demo(self, indicator_id, date, value, run_id, municipality="Maranhão"):
        with self.connection() as c:
            c.execute(
                "INSERT INTO observations(indicator_id,municipality,reference_date,value,source_url,collected_at,run_id) "
                "VALUES (?,?,?,?,'demo://dados-sinteticos',datetime('now'),?) "
                "ON CONFLICT(indicator_id,municipality,reference_date) DO UPDATE SET "
                "value=excluded.value,source_url=excluded.source_url,collected_at=excluded.collected_at,run_id=excluded.run_id "
                "WHERE observations.source_url LIKE 'demo://%'",
                (indicator_id, municipality, date, float(value), run_id),
            )
    def upsert_many(self, observations):
        rows = [
            (
                item["indicator_id"], item.get("municipality", "Maranhão"), item.get("municipality_code"),
                item["date"], float(item["value"]), item["source_url"], item["run_id"],
            )
            for item in observations
        ]
        with self.connection() as c:
            c.executemany(
                "INSERT INTO observations(indicator_id,municipality,municipality_code,reference_date,value,source_url,collected_at,run_id) "
                "VALUES (?,?,?,?,?,?,datetime('now'),?) "
                "ON CONFLICT(indicator_id,municipality,reference_date) DO UPDATE SET "
                "municipality_code=COALESCE(excluded.municipality_code,observations.municipality_code),"
                "value=excluded.value,source_url=excluded.source_url,collected_at=excluded.collected_at,run_id=excluded.run_id",
                rows,
            )
    def backfill_municipality_codes(self, codes_by_name):
        with self.connection() as c:
            c.executemany(
                "UPDATE observations SET municipality_code=? WHERE municipality=? AND municipality_code IS NULL",
                [(code, name) for name, code in codes_by_name.items()],
            )
    def observations(self, indicator_id, municipality, include_demo=False):
        query = "SELECT municipality,reference_date,value,source_url,collected_at,municipality_code FROM observations WHERE indicator_id=? AND municipality=?"
        params = [indicator_id, municipality]
        if not include_demo:
            query += " AND source_url NOT LIKE 'demo://%'"
        query += " ORDER BY reference_date"
        with self.connection() as c: return pd.read_sql_query(query, c, params=params)
    def latest_public_observation(self, indicator_id, municipality=None):
        query = (
            "SELECT municipality,reference_date,collected_at FROM observations "
            "WHERE indicator_id=? AND source_url NOT LIKE 'demo://%'"
        )
        params = [indicator_id]
        if municipality is not None:
            query += " AND municipality=?"
            params.append(municipality)
        query += " ORDER BY reference_date DESC,collected_at DESC LIMIT 1"
        with self.connection() as c:
            row = c.execute(query, params).fetchone()
        return dict(row) if row else None
    def municipal_observations(self, indicator_id, include_demo=False):
        query = "SELECT municipality,municipality_code,reference_date,value,source_url,collected_at FROM observations WHERE indicator_id=? AND municipality LIKE '% - MA'"
        params = [indicator_id]
        if not include_demo:
            query += " AND source_url NOT LIKE 'demo://%'"
        query += " ORDER BY reference_date"
        with self.connection() as c: return pd.read_sql_query(query, c, params=params)
    def query_observations(self, year, indicator_id=None, municipality=None, include_demo=False, limit=1000, offset=0):
        start_date = f"{year:04d}-01-01"
        end_date = f"{year:04d}-12-31"
        filters = ["reference_date >= ?", "reference_date <= ?"]
        params = [start_date, end_date]
        if indicator_id is not None:
            filters.append("indicator_id = ?")
            params.append(indicator_id)
        if municipality is not None:
            filters.append("municipality = ?")
            params.append(municipality)
        if not include_demo:
            filters.append("source_url NOT LIKE 'demo://%'")
        where_clause = " AND ".join(filters)
        with self.connection() as c:
            total = c.execute(
                f"SELECT COUNT(*) FROM observations WHERE {where_clause}", params,
            ).fetchone()[0]
            rows = c.execute(
                "SELECT indicator_id,municipality,municipality_code,reference_date,value,"
                "source_url,collected_at "
                f"FROM observations WHERE {where_clause} "
                "ORDER BY indicator_id,municipality,reference_date LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
        return [dict(row) for row in rows], total
    def latest_run(self, source):
        with self.connection() as c:
            rows = c.execute(
                "SELECT source,started_at,ended_at,status,detail FROM collection_runs "
                "WHERE source=? ORDER BY id DESC LIMIT 1", (source,),
            ).fetchone()
        return dict(rows) if rows else None
    def recent_runs(self, limit=20):
        with self.connection() as c:
            return pd.read_sql_query(
                "SELECT source,started_at,ended_at,status,detail FROM collection_runs ORDER BY id DESC LIMIT ?",
                c, params=(limit,),
            )
    def delete_demo_observations(self, indicator_id, municipality):
        with self.connection() as c: c.execute("DELETE FROM observations WHERE indicator_id=? AND municipality=? AND source_url LIKE 'demo://%'", (indicator_id,municipality))
    def delete_observations(self, indicator_id, municipality):
        with self.connection() as c: c.execute("DELETE FROM observations WHERE indicator_id=? AND municipality=?", (indicator_id,municipality))
