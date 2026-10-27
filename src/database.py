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
        try: yield conn; conn.commit()
        finally: conn.close()
    def initialize(self):
        with self.connection() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS collection_runs (id INTEGER PRIMARY KEY, source TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT, status TEXT NOT NULL, detail TEXT);
            CREATE TABLE IF NOT EXISTS observations (id INTEGER PRIMARY KEY, indicator_id TEXT NOT NULL, municipality TEXT NOT NULL DEFAULT 'Maranhão', reference_date TEXT NOT NULL, value REAL NOT NULL, source_url TEXT NOT NULL, collected_at TEXT NOT NULL, run_id INTEGER, UNIQUE(indicator_id, municipality, reference_date), FOREIGN KEY(run_id) REFERENCES collection_runs(id));
            """)
    def start_run(self, source):
        with self.connection() as c:
            cur=c.execute("INSERT INTO collection_runs(source,started_at,status) VALUES (?,datetime('now'),'running')", (source,)); return cur.lastrowid
    def finish_run(self, run_id, status, detail=""):
        with self.connection() as c: c.execute("UPDATE collection_runs SET ended_at=datetime('now'),status=?,detail=? WHERE id=?", (status,detail,run_id))
    def upsert(self, indicator_id, date, value, source_url, run_id, municipality="Maranhão"):
        with self.connection() as c: c.execute("INSERT INTO observations(indicator_id,municipality,reference_date,value,source_url,collected_at,run_id) VALUES (?,?,?,?,?,datetime('now'),?) ON CONFLICT(indicator_id,municipality,reference_date) DO UPDATE SET value=excluded.value,source_url=excluded.source_url,collected_at=excluded.collected_at,run_id=excluded.run_id", (indicator_id,municipality,date,float(value),source_url,run_id))
    def observations(self, indicator_id, municipality):
        with self.connection() as c: return pd.read_sql_query("SELECT reference_date,value,source_url,collected_at FROM observations WHERE indicator_id=? AND municipality=? ORDER BY reference_date", c, params=(indicator_id,municipality))
    def municipal_observations(self, indicator_id):
        with self.connection() as c: return pd.read_sql_query("SELECT municipality,reference_date,value,source_url,collected_at FROM observations WHERE indicator_id=? AND municipality LIKE '% - MA' ORDER BY reference_date", c, params=(indicator_id,))
    def delete_demo_observations(self, indicator_id, municipality):
        with self.connection() as c: c.execute("DELETE FROM observations WHERE indicator_id=? AND municipality=? AND source_url LIKE 'demo://%'", (indicator_id,municipality))
    def delete_observations(self, indicator_id, municipality):
        with self.connection() as c: c.execute("DELETE FROM observations WHERE indicator_id=? AND municipality=?", (indicator_id,municipality))
