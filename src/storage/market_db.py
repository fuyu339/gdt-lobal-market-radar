"""Revision-preserving, gate-aware SQLite storage. Raw data is never overwritten."""
from __future__ import annotations
import hashlib, json, sqlite3
from datetime import datetime, timezone
from pathlib import Path

COLUMNS = ("instrument_id","source_id","timeframe","bar_start","bar_end",
           "trade_date","timezone","open","high","low","close","volume",
           "turnover","bid_ask_type","tick_size","adjustment_type",
           "adjustment_factor","retrieved_at","is_closed","revision")

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS instruments (
 instrument_id TEXT PRIMARY KEY, symbol TEXT NOT NULL UNIQUE, metadata_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots (
 snapshot_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, cutoff_utc TEXT NOT NULL,
 config_hash TEXT NOT NULL, content_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS raw_bars (
 id INTEGER PRIMARY KEY, snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
 instrument_id TEXT NOT NULL REFERENCES instruments(instrument_id),
 source_id TEXT NOT NULL, timeframe TEXT NOT NULL, bar_start TEXT, bar_end TEXT,
 trade_date TEXT NOT NULL, timezone TEXT, open REAL, high REAL, low REAL, close REAL,
 volume REAL, turnover REAL, bid_ask_type TEXT, tick_size REAL,
 adjustment_type TEXT, adjustment_factor REAL, retrieved_at TEXT NOT NULL,
 is_closed INTEGER, revision INTEGER NOT NULL, content_hash TEXT NOT NULL,
 validation_reasons_json TEXT NOT NULL, UNIQUE(snapshot_id,instrument_id,source_id,timeframe,trade_date,revision));
CREATE TABLE IF NOT EXISTS clean_bars (
 snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
 instrument_id TEXT NOT NULL REFERENCES instruments(instrument_id),
 source_id TEXT NOT NULL, timeframe TEXT NOT NULL, bar_start TEXT, bar_end TEXT,
 trade_date TEXT NOT NULL, timezone TEXT, open REAL, high REAL, low REAL, close REAL,
 volume REAL, turnover REAL, bid_ask_type TEXT, tick_size REAL,
 adjustment_type TEXT, adjustment_factor REAL, retrieved_at TEXT NOT NULL,
 is_closed INTEGER, revision INTEGER NOT NULL,
 PRIMARY KEY(snapshot_id,instrument_id,source_id,timeframe,trade_date));
CREATE TABLE IF NOT EXISTS data_quality (
 snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id), instrument_id TEXT NOT NULL,
 source_id TEXT NOT NULL,timeframe TEXT NOT NULL,grade TEXT NOT NULL,
 research_eligible INTEGER NOT NULL CHECK(research_eligible IN(0,1)),
 status TEXT NOT NULL,candidate_count INTEGER NOT NULL,valid_count INTEGER NOT NULL,
 first_date TEXT,last_date TEXT,coverage REAL,reasons_json TEXT NOT NULL,
 PRIMARY KEY(snapshot_id,instrument_id,source_id,timeframe));
CREATE TABLE IF NOT EXISTS source_log (
 snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id), instrument_id TEXT NOT NULL,
 source_id TEXT NOT NULL, requested_resource TEXT NOT NULL, status TEXT NOT NULL,
 response_bytes INTEGER, sha256 TEXT, retrieved_at TEXT, detail_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS corporate_actions (
 instrument_id TEXT NOT NULL,source_id TEXT NOT NULL,ex_date TEXT NOT NULL,
 action_kind TEXT NOT NULL,value REAL,available_at TEXT NOT NULL,
 PRIMARY KEY(instrument_id,source_id,ex_date,action_kind,available_at));
CREATE TABLE IF NOT EXISTS trading_calendar (
 instrument_id TEXT NOT NULL,trade_date TEXT NOT NULL,source_id TEXT NOT NULL,
 is_session INTEGER NOT NULL, PRIMARY KEY(instrument_id,trade_date,source_id));
CREATE INDEX IF NOT EXISTS raw_history_idx ON raw_bars(instrument_id,source_id,timeframe,trade_date);
CREATE VIEW IF NOT EXISTS research_bars AS
 SELECT c.* FROM clean_bars c JOIN data_quality q
 USING (snapshot_id,instrument_id,source_id,timeframe)
 WHERE q.research_eligible=1 AND q.grade IN ('S','A','B');
"""


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",",":"), allow_nan=False)


def digest(obj) -> str:
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def connect(path: str | Path) -> sqlite3.Connection:
    """Return an initialized connection; caller owns and must close it."""
    db = sqlite3.connect(path)
    try:
        db.executescript(SCHEMA)
    except BaseException:
        db.close()
        raise
    return db


def row_hash(row: dict) -> str:
    return digest({k:row.get(k) for k in COLUMNS if k not in ("revision","retrieved_at")})


def store_snapshot(db, instruments, groups, source_log, cutoff, config_hash) -> str:
    """Groups contain source-specific rows, metadata and quality; snapshot deterministic.

    A data-quality gate is separate from structural cleanliness. Caller explicitly
    sets eligibility; no code silently upgrades candidate data.
    """
    contents = {
        "config_hash":config_hash,"cutoff":cutoff,
        "groups":[{"id":g["instrument_id"],"source":g["source_id"],
                   "rows":[row_hash(r) for r in g["valid"] + g["rejected"]],
                   "quality":g["quality"]} for g in groups]
    }
    snapshot_id = digest(contents)
    now = datetime.now(timezone.utc).isoformat()
    with db:
        if db.execute("SELECT 1 FROM snapshots WHERE snapshot_id=?",(snapshot_id,)).fetchone():
            return snapshot_id
        for instr in instruments:
            db.execute("INSERT INTO instruments VALUES (?,?,?) ON CONFLICT(instrument_id) DO NOTHING",
                       (instr["instrument_id"],instr["symbol"],canonical(instr)))
        db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?)",(snapshot_id,now,cutoff,config_hash,digest(contents)))
        for g in groups:
            for r in g["valid"] + g["rejected"]:
                rh=row_hash(r)
                p=(r["instrument_id"],r["source_id"],r["timeframe"],r["trade_date"])
                historical=db.execute("SELECT revision,content_hash FROM raw_bars WHERE instrument_id=? AND source_id=? AND timeframe=? AND trade_date=? ORDER BY revision DESC",p).fetchall()
                matches=[v for v,h in historical if h==rh]
                rev=matches[0] if matches else (historical[0][0]+1 if historical else 0)
                # Duplicate payloads within a single download remain individually audited
                # in quality reasons but need not duplicate raw storage of identical facts.
                vals=[r.get(k) if k!="revision" else rev for k in COLUMNS]
                db.execute(f"INSERT OR IGNORE INTO raw_bars(snapshot_id,{','.join(COLUMNS)},content_hash,validation_reasons_json) VALUES ({','.join('?' for _ in range(len(COLUMNS)+3))})",
                           [snapshot_id]+vals+[rh,canonical(r.get("validation_reasons",[]))])
                if not r.get("validation_reasons"):
                    db.execute(f"INSERT INTO clean_bars(snapshot_id,{','.join(COLUMNS)}) VALUES ({','.join('?' for _ in range(len(COLUMNS)+1))})",[snapshot_id]+vals)
            q=g["quality"]
            db.execute("INSERT INTO data_quality VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (snapshot_id,g["instrument_id"],g["source_id"],"D1",q["grade"],int(q["research_eligible"]),q["status"],q["candidate_count"],q["valid_count"],q["first_date"],q["last_date"],q["coverage"],canonical(q)))
        for log in source_log:
            db.execute("INSERT INTO source_log VALUES (?,?,?,?,?,?,?,?,?)",
                       (snapshot_id,log["instrument_id"],log["source_id"],log["url"],log["status"],log.get("response_bytes"),log.get("sha256"),log.get("retrieved_at"),canonical(log)))
    return snapshot_id
