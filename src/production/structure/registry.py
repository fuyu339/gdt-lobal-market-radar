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
import pandas as pd

from . import ClusterVersion, record_cluster_versions, _utc
from src.production.data.storage import _safe_db_path

NATIVE_CATALOG_SCOPE_PREFIX = "native-reviewed-catalog:"

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS batches (
  scope TEXT NOT NULL, known_at TEXT NOT NULL, batch_id TEXT NOT NULL UNIQUE,
  input_hash TEXT NOT NULL, status TEXT NOT NULL CHECK(status='CANDIDATE_ONLY'),
  PRIMARY KEY(scope, known_at)
);
CREATE TABLE IF NOT EXISTS batch_prefix_commitments (
  scope TEXT NOT NULL, known_at TEXT NOT NULL, payload_json TEXT NOT NULL, payload_hash TEXT NOT NULL,
  PRIMARY KEY(scope,known_at),
  FOREIGN KEY(scope,known_at) REFERENCES batches(scope,known_at)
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
    for table in ("batches","zone_versions","batch_zones","batch_prefix_commitments")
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


def _input_hash(proposal, commitment):
    # Legacy unbound batches keep their exact historical identities. A new
    # prefix-bound batch includes commitment bytes in its membership identity;
    # deleting a commitment cannot silently turn it into a valid legacy batch.
    return _sha(proposal) if commitment is None else _sha({
        "schema":"CANDIDATE_PREFIX_V1","zones":proposal,"prefix_commitment":commitment})


def candidate_prefix_commitment(frames,market_as_of,known_at,execution_tf,*,snapshot_id=None,event_frame=None):
    """Commit the exact data and availability prefix used by candidate detection.

    This is data binding, NOT an independent source/market-clock attestation.
    Synthetic and incomplete inputs can create candidate commitments but cannot
    be promoted to actual runtime proof; the actual reader rechecks the approved
    source, exact snapshot, market/decision clocks and per-row retrieval time.
    """
    from src.production.integration.pa_adapter import historical_prefix_digests
    from src.production.structure.formal_replay import _availability_digests
    market,known=_utc(market_as_of),_utc(known_at)
    if market>known or execution_tf not in {"D1","H4"}:
        raise ValueError("invalid candidate prefix clocks or execution timeframe")
    prefix={t:f.loc[f.index.tz_convert("UTC")<=market] for t,f in frames.items()}
    event_digest=None if event_frame is None else historical_prefix_digests({"H4":event_frame},market)["H4"]
    event_availability=None
    if event_frame is not None:
        ep=event_frame.loc[event_frame.index.tz_convert("UTC")<=market]
        event_availability=_availability_digests({"H4":ep},market,known)["H4"]
    return {"schema":"CANDIDATE_PREFIX_V1","market_as_of":_stamp(market),"known_at":_stamp(known),
            "execution_timeframe":execution_tf,"snapshot_id":snapshot_id,
            "prefix_digests":historical_prefix_digests(prefix,market),
            "availability_digests":_availability_digests(prefix,market,known),
            "row_counts":{t:len(f) for t,f in prefix.items()},
            "event_prefix_digest":event_digest,"event_availability_digest":event_availability}


def _material(record):
    return {k:v for k,v in record.items() if k not in {"first_known_at","version_known_at","zone_version"}}


# Exact version provenance is independently recoverable from the existing
# immutable membership links. Historical batch IDs deliberately hash geometry
# material, not numeric version IDs; identical material can recur (A/B/A).
# Checking the origin/first/adjacent links and current latest-as-of pointer
# closes that referential gap without rewriting previous hashes or asserting
# that the application's claimed known_at clock is externally trusted.
_VERSION_LINK_FIELDS = """
v.*,
origin.zone_version AS origin_batch_version,
genesis.version_known_at AS genesis_version_known_at,
genesis.first_known_at AS genesis_first_known_at,
genesis_origin.zone_version AS genesis_origin_batch_version,
previous.version_known_at AS previous_version_known_at,
previous.first_known_at AS previous_first_known_at,
previous_origin.zone_version AS previous_origin_batch_version
"""
_VERSION_LINK_JOINS = """
LEFT JOIN batch_zones origin ON origin.scope=v.scope AND origin.zone_id=v.zone_id
   AND origin.known_at=v.version_known_at
LEFT JOIN zone_versions genesis ON genesis.scope=v.scope AND genesis.zone_id=v.zone_id AND genesis.zone_version=1
LEFT JOIN batch_zones genesis_origin ON genesis_origin.scope=v.scope AND genesis_origin.zone_id=v.zone_id
   AND genesis_origin.known_at=genesis.version_known_at
LEFT JOIN zone_versions previous ON previous.scope=v.scope AND previous.zone_id=v.zone_id
   AND previous.zone_version=v.zone_version-1
LEFT JOIN batch_zones previous_origin ON previous_origin.scope=v.scope AND previous_origin.zone_id=v.zone_id
   AND previous_origin.known_at=previous.version_known_at
"""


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
        # A valid payload hash cannot by itself prove the numeric version was
        # ever selected in its own origin batch. Check exact first-recognition
        # and immediate predecessor links as well. This does not constitute a
        # complete audit of every historical batch or an actual-time signer.
        version=row["zone_version"]
        if (row["origin_batch_version"]!=version or row["genesis_origin_batch_version"]!=1
            or row["genesis_version_known_at"]!=row["first_known_at"]
            or row["genesis_first_known_at"]!=row["first_known_at"]
            or (version>1 and (row["previous_origin_batch_version"]!=version-1
                or row["previous_first_known_at"]!=row["first_known_at"]
                or row["previous_version_known_at"] is None
                or not row["first_known_at"]<=row["previous_version_known_at"]<row["version_known_at"]))):
            raise ValueError("REGISTRY_VERSION_LINEAGE_INTEGRITY_MISMATCH")
        return value

    def _version(self,scope,zid,as_of=None):
        sql="SELECT "+_VERSION_LINK_FIELDS+" FROM zone_versions v "+_VERSION_LINK_JOINS+" WHERE v.scope=? AND v.zone_id=?"
        params=[scope,zid]
        if as_of is not None:
            sql+=" AND v.version_known_at<=?";params.append(as_of)
        r=self.db.execute(sql+" ORDER BY v.zone_version DESC LIMIT 1",params).fetchone()
        return self._decode_version(r,scope,as_of) if r else None

    def get_version(self,scope,zone_id,zone_version,as_of):
        """Explicit historical version, not a claim it remains the latest.

        This is the frozen-event lookup. Exact origin/lineage must hold,
        but the explicitly requested older version remains valid for reading
        after later observations if it was already known by the cutoff.
        """
        scope=self._scope(scope); cutoff=_stamp(as_of)
        sql="SELECT "+_VERSION_LINK_FIELDS+" FROM zone_versions v "+_VERSION_LINK_JOINS+"""
             WHERE v.scope=? AND v.zone_id=? AND v.zone_version=? AND v.version_known_at<=?"""
        r=self.db.execute(sql,(scope,zone_id,int(zone_version),cutoff)).fetchone()
        return self._decode_version(r,scope,cutoff) if r else None

    def as_of(self,scope,as_of):
        """Latest *complete observed membership* for this scope known by cutoff.

        Missing observations return None. An explicitly recorded empty snapshot
        returns an empty zones list, which differs from missing evidence.
        """
        scope=self._scope(scope); cutoff=_stamp(as_of)
        batch=self.db.execute("SELECT batch_id, known_at, status, input_hash FROM batches WHERE scope=? AND known_at<=? ORDER BY known_at DESC LIMIT 1",(scope,cutoff)).fetchone()
        if batch is None:return None
        # Resolve the exact latest version actually known at this historical
        # batch cutoff. Reusing a stale A version when A material reappears
        # after B would otherwise satisfy the material/prefix hashes.
        sql="SELECT "+_VERSION_LINK_FIELDS+""",
            (SELECT MAX(latest.zone_version) FROM zone_versions latest
             WHERE latest.scope=b.scope AND latest.zone_id=b.zone_id
             AND latest.version_known_at<=b.known_at) AS expected_latest_version,
            (SELECT MAX(latest.version_known_at) FROM zone_versions latest
             WHERE latest.scope=b.scope AND latest.zone_id=b.zone_id
             AND latest.version_known_at<=b.known_at) AS expected_latest_known_at
            FROM batch_zones b JOIN zone_versions v USING(scope,zone_id,zone_version)
            """+_VERSION_LINK_JOINS+"""
            WHERE b.scope=? AND b.known_at=? ORDER BY b.zone_id"""
        rows=self.db.execute(sql,(scope,batch["known_at"])).fetchall()
        values=[]
        for r in rows:
            value=self._decode_version(r,scope,batch["known_at"])
            if (r["expected_latest_version"]!=r["zone_version"]
                or r["expected_latest_known_at"]!=r["version_known_at"]):
                raise ValueError("REGISTRY_BATCH_VERSION_SELECTION_INTEGRITY_MISMATCH")
            values.append(value)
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
        bound=self.db.execute("SELECT payload_json,payload_hash FROM batch_prefix_commitments WHERE scope=? AND known_at=?",
                              (scope,batch["known_at"])).fetchone()
        commitment=None
        if bound is not None:
            commitment=json.loads(bound["payload_json"])
            if (not isinstance(commitment,dict) or commitment.get("schema")!="CANDIDATE_PREFIX_V1"
                or commitment.get("known_at")!=batch["known_at"] or _sha(commitment)!=bound["payload_hash"]):
                raise ValueError("REGISTRY_PREFIX_COMMITMENT_INTEGRITY_MISMATCH")
        if (_input_hash(proposal,commitment)!=batch["input_hash"] or
            _sha([scope,batch["known_at"],batch["input_hash"]])!=batch["batch_id"] or
            batch["status"]!="CANDIDATE_ONLY"):
            raise ValueError("REGISTRY_BATCH_MEMBERSHIP_INTEGRITY_MISMATCH")
        result={k:batch[k] for k in ("batch_id","known_at","status")}|{"zones":values,"formal_eligible":False}
        if commitment is not None:result["prefix_commitment"]=commitment
        return result

    def native_catalog_batch_for_market_root(self,scope,market_as_of,as_of):
        """Exact *recorded* market root, bounded by actual knowledge cutoff.

        This is a diagnostic lookup, not a historical availability override.
        Re-resolve through :meth:`as_of`; never use a self-hashed JSON extract
        as proof of candidate content. Multiple matches indicate corruption.
        """
        scope=self._scope(scope)
        if not scope.startswith(NATIVE_CATALOG_SCOPE_PREFIX):
            raise ValueError("NATIVE_CATALOG_SCOPE_REQUIRED")
        market=pd.Timestamp(market_as_of)
        if pd.isna(market) or market.tz is None:raise ValueError("NATIVE_MARKET_ROOT_TIME_REQUIRED")
        root=market.tz_convert("UTC").isoformat(); cutoff=_stamp(as_of)
        rows=self.db.execute("""SELECT known_at FROM batch_prefix_commitments
            WHERE scope=? AND known_at<=? AND
            json_extract(payload_json,'$.authenticated_native_catalog.market_as_of')=?
            ORDER BY known_at""",(scope,cutoff,root)).fetchall()
        if not rows:return None
        if len(rows)!=1:raise ValueError("NATIVE_MARKET_ROOT_NOT_UNIQUE")
        batch=self.as_of(scope,rows[0]["known_at"])
        if (not batch or batch["known_at"]!=rows[0]["known_at"] or
            (batch.get("prefix_commitment") or {}).get("authenticated_native_catalog",{}).get("market_as_of")!=root):
            raise ValueError("NATIVE_MARKET_ROOT_BINDING_MISMATCH")
        return batch

    def observed_presence_suffix(self,scope,zone_id,as_of):
        """Read consecutive recorded candidate membership, never effective age.

        There is no expected observation cadence or trusted runtime clock in
        this registry. A gap between observations is therefore not evidence
        of continuous validity. Explicit recorded absence terminates the
        suffix, including when the exact same material/version reappears.
        Each inspected batch is decoded through the ordinary integrity reader.
        """
        scope=self._scope(scope);cutoff=_stamp(as_of)
        if not isinstance(zone_id,str) or not zone_id:raise ValueError("zone identity required")
        records=[];boundary=None;current=None;first_same=None;same_version=True
        # Only exact registered batches at or before cutoff. Stop at the
        # first recorded absence rather than infer from first_known_at.
        dates=self.db.execute("SELECT known_at FROM batches WHERE scope=? AND known_at<=? ORDER BY known_at DESC",
                              (scope,cutoff))
        for record in dates:
            batch=self.as_of(scope,record["known_at"])
            if batch is None or batch["known_at"]!=record["known_at"]:raise ValueError("REGISTRY_OBSERVATION_INTEGRITY_MISMATCH")
            zone=next((z for z in batch["zones"] if z["zone_id"]==zone_id),None)
            if zone is None:
                boundary={"known_at":batch["known_at"],"batch_id":batch["batch_id"]}
                break
            if current is None:current=zone
            if (zone["timeframe"],zone["kind"])!=(current["timeframe"],current["kind"]):
                raise ValueError("REGISTRY_OBSERVATION_ROLE_INTEGRITY_MISMATCH")
            if zone["zone_version"]!=current["zone_version"]:same_version=False
            if same_version:first_same=batch["known_at"]
            records.append((batch["known_at"],batch["batch_id"],zone["zone_version"],
                            "prefix_commitment" in batch))
        out={"status":"RECORDED_CANDIDATE_PRESENCE_ONLY" if records else
                 "NOT_PRESENT_AT_LATEST_RECORDED_BATCH" if boundary else "NO_RECORDED_BATCH",
             "scope":scope,"zone_id":zone_id,"as_of":cutoff,
             "current_version":None if current is None else current["zone_version"],
             "role":None if current is None else current["kind"],
             "timeframe":None if current is None else current["timeframe"],
             "recorded_first_known_at":None if current is None else current["first_known_at"],
             "oldest_present_observation":records[-1][0] if records else None,
             "latest_present_observation":records[0][0] if records else None,
             "oldest_same_version_observation":first_same,
             "present_observation_count":len(records),
             "prefix_committed_observation_count":sum(r[3] for r in records),
             "previous_recorded_absence":boundary,
             "observation_membership_sha256":_sha(records),
             "continuous_effective_age_verified":False,"zone_age":None,
             "trusted_observation_time_verified":False,"formal_eligible":False}
        out["proof_sha256"]=_sha(out)
        return out

    def append_native_catalog(self,scope,clustering,*,parent_links=None,commitment_builder):
        """Actual-clock append for reserved stable native catalog scope.

        Original catalog authentication is independently reconstructed by the
        integration reader. A caller cannot nominate a past native known_at.
        Generic append is refused for this reserved scope. This is an
        application-level clock guarantee, not an external signed time source.
        """
        if not isinstance(scope,str) or not scope.startswith(NATIVE_CATALOG_SCOPE_PREFIX) or not callable(commitment_builder):
            raise ValueError("NATIVE_CATALOG_REGISTRY_SCOPE_OR_BUILDER_INVALID")
        known=pd.Timestamp.now(tz="UTC")
        commitment=commitment_builder(known)
        return self._append(scope,clustering,known,parent_links=parent_links,
                            prefix_commitment=commitment,native_actual=True)

    def append(self,scope,clustering,known_at,*,parent_links=None,prefix_commitment=None):
        if isinstance(scope,str) and scope.startswith(NATIVE_CATALOG_SCOPE_PREFIX):
            raise ValueError("NATIVE_CATALOG_REQUIRES_ACTUAL_CLOCK_APPEND")
        return self._append(scope,clustering,known_at,parent_links=parent_links,
                            prefix_commitment=prefix_commitment,native_actual=False)

    def _append(self,scope,clustering,known_at,*,parent_links=None,prefix_commitment=None,native_actual=False):
        """Persist a candidate geometry snapshot with optional stable parent IDs.

        parent_links maps child merged ID -> parent merged ID (candidate only).
        Both must be present in this SAME snapshot, parent MN/W1 and lower TF
        child D1/H4; association does not certify an eligible higher-level zone.
        Capturing the actual parent's version makes later revisions auditable.
        Reusing same cutoff for different content is rejected. Later timestamp
        records revision; older historical snapshots stay queryable unchanged.
        """
        scope=self._scope(scope); when=_stamp(known_at)
        if prefix_commitment is not None:
            if (not isinstance(prefix_commitment,dict) or prefix_commitment.get("schema")!="CANDIDATE_PREFIX_V1"
                or prefix_commitment.get("known_at")!=when or _stamp(prefix_commitment["market_as_of"])>when):
                raise ValueError("invalid candidate prefix commitment")
            # Canonical defensive copy: this never grants source authority.
            prefix_commitment=json.loads(_canon(prefix_commitment))
        native_binding=None
        if native_actual:
            native_binding=(prefix_commitment or {}).get("authenticated_native_catalog")
            if (not isinstance(native_binding,dict)
                    or native_binding.get("schema")!="NATIVE_AUTHENTICATED_CATALOG_CONTINUITY_V1"
                    or _stamp(native_binding["market_as_of"])!=_stamp(prefix_commitment["market_as_of"])
                    or _stamp(native_binding["original_registry_known_at"])>when):
                raise ValueError("NATIVE_CATALOG_COMMITMENT_INVALID")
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
        input_hash=_input_hash(proposal,prefix_commitment)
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
            if native_actual and last:
                # Market close chronology, not just actual append time. Guard
                # inside the same write transaction to prevent a concurrent
                # capture from silently inserting a stale/revised root.
                prev=self.as_of(scope,last)
                previous=(prev.get("prefix_commitment") or {}).get("authenticated_native_catalog") if prev else None
                if (not isinstance(previous,dict)
                        or previous.get("schema")!="NATIVE_AUTHENTICATED_CATALOG_CONTINUITY_V1"
                        or _stamp(previous["market_as_of"])>=_stamp(native_binding["market_as_of"])):
                    raise ValueError("NATIVE_CATALOG_NONINCREASING_OR_UNVERIFIED_MARKET_ROOT")
            self.db.execute("INSERT INTO batches VALUES(?,?,?,?,?)",(scope,when,batchid,input_hash,"CANDIDATE_ONLY"))
            if prefix_commitment is not None:
                self.db.execute("INSERT INTO batch_prefix_commitments VALUES(?,?,?,?)",
                    (scope,when,_canon(prefix_commitment),_sha(prefix_commitment)))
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
