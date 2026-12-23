"""v1.2 development-only price access, deliberately without an OOS entrypoint.

Real use is unavailable until a frozen, rights-qualified split is registered.
The reader is not a policy bypass or a replacement for the future physical
separation of certified holdout data. It is bounded at the SQL query itself.
"""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs/research-v1.2"


def _utc_z(value):
    if not isinstance(value, str):
        raise ValueError("CANONICAL_UTC_REQUIRED")
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise ValueError("CANONICAL_UTC_REQUIRED") from None
    if parsed.strftime("%Y-%m-%dT%H:%M:%SZ") != value:
        raise ValueError("CANONICAL_UTC_REQUIRED")
    return value


def _validate_grant(freeze, split, instrument, timeframe, snapshot, source, start, end, *, usage=None):
    # An explicit, positive grant is needed; absent or pending must fail closed.
    if freeze.get("pending_decisions") != [] or freeze.get("status") != "FROZEN_APPROVED":
        raise PermissionError("BLOCKED_V12_PARAMETERS_NOT_FROZEN")
    if freeze.get("execution_allowed") is not True or split.get("status") != "FROZEN_DEVELOPMENT_ONLY":
        raise PermissionError("BLOCKED_V12_DATA_GRANT_NOT_READY")
    if split.get("holdout_access") != "LOCKED_NO_PRICES_NO_SIGNALS_NO_COUNTS_NO_RESULTS":
        raise PermissionError("BLOCKED_V12_HOLDOUT_NOT_LOCKED")
    matches = [g for g in split.get("development_grants", [])
               if (g.get("instrument_id"), g.get("timeframe"), g.get("snapshot_id"), g.get("source_id"))
               == (instrument, timeframe, snapshot, source)]
    if len(matches) != 1:
        raise PermissionError("BLOCKED_V12_EXACT_GRANT_REQUIRED")
    g = matches[0]
    if (g.get("rights_verified") is not True or g.get("research_quality_approved") is not True
            or g.get("physical_development_storage_verified") is not True
            or g.get("purpose") != "M1_DEVELOPMENT_ONLY"
            or g.get("calendar_verified") is not True):
        raise PermissionError("BLOCKED_V12_GRANT_INCOMPLETE")
    a,b,c,d = map(_utc_z,(start,end,g.get("warmup_start_utc"),g.get("development_end_utc")))
    if not c <= a < b <= d:
        raise PermissionError("BLOCKED_V12_OUTSIDE_DEVELOPMENT_WINDOW")
    # §7.1 short-history exception is not a normal M2/5-year research grant.
    # Fail closed for any generic access, contradictory flags, or partial scope.
    short = (g.get("qualification_scope") == "B_SHORT_GEOMETRY_ONLY"
             or g.get("formal_five_year_qualification") is False)
    if short:
        if (g.get("qualification_scope") != "B_SHORT_GEOMETRY_ONLY"
                or g.get("formal_five_year_qualification") is not False
                or g.get("m2_execution_allowed") is not False
                or usage != "M1_GEOMETRY_PRECOUNT" or a != c or b != d):
            raise PermissionError("BLOCKED_V12_SHORT_GEOMETRY_ONLY")
        segments = [x for x in g.get("precount_segments", [])
                    if x.get("warmup_start_utc") == start and x.get("end_utc") == end
                    and x.get("scope") == "SINGLE_ASSET_GEOMETRY_DIAGNOSTIC"
                    and x.get("segment_name") == "TRAIN"]
        if len(segments) != 1:
            raise PermissionError("BLOCKED_V12_SHORT_EXACT_PRECOUNT_SEGMENT")
    return g


def _read_window(database, *, instrument, timeframe, snapshot, source, start, end):
    # Canonical UTC text only. Require the entire bar within the authorized
    # window; the upper boundary includes a bar ending there, not beginning there.
    with closing(sqlite3.connect(Path(database).resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        return [dict(r) for r in db.execute("""
            SELECT bar_start,bar_end,open,high,low,close,volume,turnover,
                   bid_ask_type,tick_size,adjustment_type,adjustment_factor
            FROM clean_bars
            WHERE instrument_id=? AND timeframe=? AND snapshot_id=? AND source_id=?
              AND is_closed=1
              AND strftime('%Y-%m-%dT%H:%M:%SZ',bar_start)=bar_start
              AND strftime('%Y-%m-%dT%H:%M:%SZ',bar_end)=bar_end
              AND bar_start>=? AND bar_end<=? AND bar_end>bar_start
            ORDER BY bar_end
        """,(instrument,timeframe,snapshot,source,start,end))]


def read_development_window(*, instrument, timeframe, snapshot, source, start, end, usage=None):
    """No supplied manifest, path override, OOS/end-date bypass, or full-table read.

    A future approved freeze must bind the split hash, exact source/snapshot
    grant, and a physically separate development database. This module does
    not create grants, authorize rights or allow M5. Caller must separately
    check complete session coverage, warmup and all research inputs.
    """
    freeze=json.loads((DOCS/"freeze_manifest.json").read_text(encoding="utf-8"))
    split_bytes=(DOCS/"split_manifest.json").read_bytes()
    split=json.loads(split_bytes)
    expected=freeze.get("fixed_file_sha256",{}).get("docs/research-v1.2/split_manifest.json")
    if hashlib.sha256(split_bytes).hexdigest()!=expected:
        raise PermissionError("BLOCKED_V12_SPLIT_HASH_MISMATCH")
    grant=_validate_grant(freeze,split,instrument,timeframe,snapshot,source,start,end,usage=usage)
    # A registered private development database is the only permitted path.
    folder=(ROOT.parent/"gdt-research-v1.2-private").resolve()
    path=folder/"research.sqlite"
    if grant.get("database_name")!=path.name or path.is_symlink() or not path.is_file() or path.stat().st_mode&0o077:
        raise PermissionError("BLOCKED_V12_DEVELOPMENT_DB_NOT_PRIVATE")
    return _read_window(path,instrument=instrument,timeframe=timeframe,snapshot=snapshot,
                        source=source,start=start,end=end)
