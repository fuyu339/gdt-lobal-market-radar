"""Append-only SQLite candidate zone identity/version history, production §12.9.

One instrument scope per snapshot. Observed/known-at cutoff is the actual time
the application acquired all evidence; do not backdate revised historical data
to its nominal bar timestamp. This durable registry by itself never verifies
independent methods, parent eligibility, structural scores or trading eligibility.
"""
from __future__ import annotations

from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sqlite3

from . import ClusterVersion, record_cluster_versions, _utc
from src.production.data.storage import _safe_db_path

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS batches (
  scope TEXT NOT NULL, known_at TEXT NOT NULL, batch_id TEXT NOT NULL UNIQUE,
  input_hash TEXT NOT NULL, status TEXT NOT NULL CHECK(status='CANDIDATE_ONLY'),
  PRIMARY KEY(scope, known_at)
);
CREATE TABLE IF NOT EXISTS zone_versions (
  scope TEXT NOT NULL, zone_id TEXT NOT NULL, zone_version INTEGER NOT NULL CHECK(zone_version>=1),
  first_known_at TEXT NOT NULL, version_known_at TEXT NOT NULL,
  payload_json TEXT NOT NULL, payload_hash TEXT NOT NULL,
  PRIMARY KEY(scope,zone_id,zone_version),
  FOREIGN KEY(scope,version_known_at) REFERENCES batches(scope,known_at)
);
CREATE TABLE IF NOT EXISTS batch_zones (
  scope TEXT NOT NULL, known_at TEXT NOT NULL, zone_id TEXT NOT NULL, zone_version INTEGER NOT NULL,
  PRIMARY KEY(scope,known_at,zone_id),
  FOREIGN KEY(scope,known_at) REFERENCES batches(scope,known_at),
  FOREIGN KEY(scope,zone_id,zone_version) REFERENCES zone_versions(scope,zone_id,zone_version)
);
"""
# Schema-level immutability on normal application connections, not a claim of
# cryptographic tamper-proofing against an OS or SQLite administrator.
SCHEMA += "".join(
    f"CREATE TRIGGER IF NOT EXISTS {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
    "BEGIN SELECT RAISE(ABORT,'APPEND_ONLY'); END;\n"
    for table in ("batches","zone_versions","batch_zones")
    for operation in ("UPDATE","DELETE")
)


def _stamp(x):
    """Fixed-width UTC microseconds; SQLite text comparison then equals time order."""
    t=_utc(x)
    if t.nanosecond:
        raise ValueError("sub-microsecond cutoff unsupported; refusing rounded timestamps")
    return t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _canon(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)


def _sha(x):
    return hashlib.sha256(_canon(x).encode()).hexdigest()


def _independent_tests(group, cutoff):
    """Retain evidence IDs, not mere counts. Deduplicate same TF anchor index/date.

    A structural confirmation's reaction availability must be supplied via
    observation timestamps no later than cutoff. If same index maps to different
    dates (e.g. rolling-window reindex), refuse to silently fabricate independence.
    """
    by_idx={}; by_date={}
    for z in group:
        for r in z.reactions:
            if r.state!="CONFIRMED" or r.available_idx is None:
                continue
            anchor=_stamp(r.anchor_at); con=_stamp(r.confirmed_at); observed=_stamp(r.last_observed_at)
            if not (anchor<=con<=cutoff and anchor<=observed<=cutoff):
                raise ValueError("future or inconsistent reaction timestamps")
            if r.anchor_idx<0 or r.available_idx<r.confirmed_idx or r.confirmed_idx<r.anchor_idx:
                raise ValueError("inconsistent reaction indices")
            if observed<con:
                raise ValueError("reaction observed before pivot confirmation")
            if by_idx.get(r.anchor_idx,anchor)!=anchor or by_date.get(anchor,r.anchor_idx)!=r.anchor_idx:
                raise ValueError("anchor index/date conflict within cluster")
            by_idx[r.anchor_idx]=anchor; by_date[anchor]=r.anchor_idx
    tests=[]
    for idx,anchor in sorted(by_idx.items()):
        if not tests or idx-tests[-1]["anchor_idx"]>=5:
            tests.append({"anchor_idx":idx,"anchor_at":anchor,
                          "evidence_id":_sha([group[0].timeframe,anchor])[:24]})
    return tests


def _material(record):
    return {k:v for k,v in record.items() if k not in {"first_known_at","version_known_at","zone_version"}}


class ZoneRegistry:
    """Use context manager to ensure durable close; BEGIN IMMEDIATE writes atomic."""

    def __init__(self,path):
        self.path=_safe_db_path(path,create=True)
        self.db=sqlite3.connect(self.path.as_uri()+"?mode=rw",uri=True)
        try:
            _safe_db_path(self.path,create=False)
            self.db.row_factory=sqlite3.Row
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.executescript(SCHEMA)
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.db.close()

    def _scope(self,scope):
        if not isinstance(scope,str) or not scope.strip():
            raise ValueError("non-empty instrument scope required")
        return scope

    @staticmethod
    def _decode_version(row,scope,cutoff=None):
        # Local integrity, not protection against an administrator who can
        # rewrite database and all hashes. Never trust a payload alone.
        value=json.loads(row["payload_json"])
        if (_sha(value)!=row["payload_hash"] or row["scope"]!=scope or
            any(value.get(k)!=row[k] for k in ("zone_id","zone_version","first_known_at","version_known_at")) or
            row["first_known_at"]>row["version_known_at"] or
            (cutoff is not None and row["version_known_at"]>cutoff) or
            value.get("formal_eligible") is not False or value.get("status")!="CANDIDATE_ONLY"):
            raise ValueError("REGISTRY_VERSION_INTEGRITY_MISMATCH")
        return value

    def _version(self,scope,zid,as_of=None):
        sql="SELECT * FROM zone_versions WHERE scope=? AND zone_id=?"
        params=[scope,zid]
        if as_of is not None:
            sql+=" AND version_known_at<=?";params.append(as_of)
        r=self.db.execute(sql+" ORDER BY zone_version DESC LIMIT 1",params).fetchone()
        return self._decode_version(r,scope,as_of) if r else None

    def get_version(self,scope,zone_id,zone_version,as_of):
        """Explicit old version retrieval, subject to when it was first known."""
        scope=self._scope(scope); cutoff=_stamp(as_of)
        r=self.db.execute("SELECT * FROM zone_versions WHERE scope=? AND zone_id=? AND zone_version=? AND version_known_at<=?",
                     (scope,zone_id,int(zone_version),cutoff)).fetchone()
        return self._decode_version(r,scope,cutoff) if r else None

    def as_of(self,scope,as_of):
        """Latest *complete observed membership* for this scope known by cutoff.

        Missing observations return None. An explicitly recorded empty snapshot
        returns an empty zones list, which differs from missing evidence.
        """
        scope=self._scope(scope); cutoff=_stamp(as_of)
        batch=self.db.execute("SELECT batch_id, known_at, status, input_hash FROM batches WHERE scope=? AND known_at<=? ORDER BY known_at DESC LIMIT 1",(scope,cutoff)).fetchone()
        if batch is None:return None
        rows=self.db.execute("""SELECT v.* FROM batch_zones b
            JOIN zone_versions v USING(scope,zone_id,zone_version)
            WHERE b.scope=? AND b.known_at=? ORDER BY b.zone_id""",(scope,batch["known_at"])).fetchall()
        values=[self._decode_version(r,scope,batch["known_at"]) for r in rows]
        by_id={v["zone_id"]:v for v in values}
        proposal={}
        for v in values:
            parent=v.get("parent_zone_id")
            if parent:
                pv=by_id.get(parent)
                if not pv or pv["zone_version"]!=v.get("parent_zone_version"):
                    raise ValueError("REGISTRY_PARENT_VERSION_MISMATCH")
            elif v.get("parent_zone_version") is not None:
                raise ValueError("REGISTRY_PARENT_VERSION_MISMATCH")
            proposal[v["zone_id"]]={k:x for k,x in _material(v).items() if k!="parent_zone_version"}
        if (_sha(proposal)!=batch["input_hash"] or
            _sha([scope,batch["known_at"],batch["input_hash"]])!=batch["batch_id"] or
            batch["status"]!="CANDIDATE_ONLY"):
            raise ValueError("REGISTRY_BATCH_MEMBERSHIP_INTEGRITY_MISMATCH")
        return {k:batch[k] for k in ("batch_id","known_at","status")}|{"zones":values,"formal_eligible":False}

    def append(self,scope,clustering,known_at,*,parent_links=None):
        """Persist a candidate geometry snapshot with optional stable parent IDs.

        parent_links maps child merged ID -> parent merged ID (candidate only).
        Both must be present in this SAME snapshot, parent MN/W1 and lower TF
        child D1/H4; association does not certify an eligible higher-level zone.
        Capturing the actual parent's version makes later revisions auditable.
        Reusing same cutoff for different content is rejected. Later timestamp
        records revision; older historical snapshots stay queryable unchanged.
        """
        scope=self._scope(scope); when=_stamp(known_at)
        # Reuse helper for deterministic candidate IDs and bounds, however SQL
        # is authoritative for history across process restarts/absent batches.
        candidates=record_cluster_versions(clustering,known_at)
        groups={}
        for group in clustering["clusters"]:
            ids=tuple(sorted({z.zone_id for z in group}))
            matching=[c for c in candidates.values() if c.constituent_ids==ids and c.timeframe==group[0].timeframe and c.kind==group[0].kind]
            if len(matching)!=1: raise ValueError("duplicate or ambiguous cluster membership")
            cid=matching[0].zone_id
            if cid in groups: raise ValueError("duplicate candidate identity")
            groups[cid]=group
        links={} if parent_links is None else dict(parent_links)
        for child,parent in links.items():
            if child not in candidates or parent not in candidates or child==parent:
                raise ValueError("parent link must identify distinct current registered candidates")
            a,b=candidates[child],candidates[parent]
            if a.timeframe not in ("D1","H4") or b.timeframe not in ("MN","W1") or a.kind!=b.kind:
                raise ValueError("parent link timeframe or role mismatch")
        proposal={}
        for zid,c in sorted(candidates.items()):
            group=groups[zid]
            tests=_independent_tests(group,when)
            proposal[zid]={
                "zone_id":zid,"timeframe":c.timeframe,"kind":c.kind,"zone_lower":c.zone_lower,"zone_upper":c.zone_upper,
                "constituent_ids":list(c.constituent_ids),"evidence_ids":list(c.evidence_ids),
                "method_candidates":list(c.method_candidates),"independent_tests":tests,
                "independent_test_lower_bound":len(tests),"parent_zone_id":links.get(zid),
                "status":"CANDIDATE_ONLY","formal_eligible":False,
            }
        input_hash=_sha(proposal)
        batchid=_sha([scope,when,input_hash])
        try:
            self.db.execute("BEGIN IMMEDIATE")
            existing=self.db.execute("SELECT input_hash FROM batches WHERE scope=? AND known_at=?",(scope,when)).fetchone()
            if existing:
                if existing["input_hash"]!=input_hash:
                    raise ValueError("conflicting revision at existing cutoff; use actual later known_at")
                self.db.commit(); return self.as_of(scope,known_at)
            last=self.db.execute("SELECT max(known_at) FROM batches WHERE scope=?",(scope,)).fetchone()[0]
            if last and when<last: raise ValueError("cannot backdate registry information")
            self.db.execute("INSERT INTO batches VALUES(?,?,?,?,?)",(scope,when,batchid,input_hash,"CANDIDATE_ONLY"))
            versions={}
            # Parent versions resolved before children. Only order independent
            # high-level zones first; no iteration depends on unordered input.
            for zid in sorted(proposal,key=lambda k:(proposal[k]["timeframe"] not in ("MN","W1"),k)):
                new=dict(proposal[zid])
                new["parent_zone_version"]=versions[new["parent_zone_id"]]["zone_version"] if new["parent_zone_id"] else None
                old=self._version(scope,zid)
                if old is not None and _material(old)==new:
                    persisted=old
                else:
                    persisted=new|{"first_known_at":old["first_known_at"] if old else when,
                                    "version_known_at":when,"zone_version":old["zone_version"]+1 if old else 1}
                    self.db.execute("INSERT INTO zone_versions VALUES(?,?,?,?,?,?,?)",
                        (scope,zid,persisted["zone_version"],persisted["first_known_at"],when,_canon(persisted),_sha(persisted)))
                versions[zid]=persisted
                self.db.execute("INSERT INTO batch_zones VALUES(?,?,?,?)",(scope,when,zid,persisted["zone_version"]))
            self.db.commit()
        except Exception:
            self.db.rollback(); raise
        return self.as_of(scope,known_at)
