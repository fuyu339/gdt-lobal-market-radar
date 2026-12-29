"""Shared canonical coordination contract; no credentials, prices or network.

This module's LocalCAS is only a single-host reference backend. An active
lease may authorize I/O only after a production adapter has authenticated the
actor and atomically committed/read back the transition on the one canonical
backend; copying the local file to each host is explicitly not coordination.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
import tempfile
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from src.production.publication.hybrid_release_order import check_order, _validate

OWNERS = {"cloud", "mac"}
MINUTE_LIMIT = 7
ROLLING_LIMIT = 790
# Dec 27 user-approved reservation-to-transport bound (inclusive).
RESERVATION_MAX_AGE_SECONDS = 60
HEX = re.compile(r"^[0-9a-f]{64}$")
ID = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _time(value):
    _require(isinstance(value, str), "COORD_TIME")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    _require(dt.tzinfo is not None, "COORD_TIME")
    return dt.astimezone(timezone.utc)


def reservation_fresh(state, *, actor, run_id, evaluated_at):
    """Read the immutable last debit, not a clock refreshed by CAS readback.

    This checks original age and conservative dispatch budgets; independent
    custody, authentication, source scope and provider rights remain prerequisites.
    """
    try:
        if state['owner']!=actor or state['active']['owner']!=actor or state['active']['run_id']!=run_id:
            return False
        last=state['attempts'][-1]
        if last['credits']!=1 or last['at']!=state['updated_at']:
            return False
        now=_time(evaluated_at)
        if not timedelta(0)<=now-_time(last['at'])<=timedelta(seconds=RESERVATION_MAX_AGE_SECONDS):
            return False
        # Reservation is not proof of actual dispatch time. Any earlier
        # debit may have dispatched up to 60s later, so guard the possible
        # dispatch-minute union (120s of reservation history) conservatively.
        # At most one minute's 7 credits can have aged out of the canonical
        # rolling ledger while potentially remaining in its dispatch-day.
        # Retain that margin; no timestamp refresh, no refund or re-reserve.
        attempts=[(_time(x['at']),x['credits'])for x in state['attempts']]
        if any(t>now or type(n)is not int or n<=0 for t,n in attempts):return False
        possible_minute=sum(n for t,n in attempts if t>=now-timedelta(seconds=60+RESERVATION_MAX_AGE_SECONDS))
        possible_day=sum(n for t,n in attempts if t>=now-timedelta(hours=24,seconds=RESERVATION_MAX_AGE_SECONDS))
        return possible_minute<=MINUTE_LIMIT and possible_day+MINUTE_LIMIT<=ROLLING_LIMIT
    except (KeyError,IndexError,TypeError,ValueError,AttributeError):
        return False


def _utc(value):
    return _time(value).isoformat()


def _proof(value):
    _require(isinstance(value, str) and HEX.fullmatch(value), "COORD_PROOF")


def _id(value):
    _require(isinstance(value, str) and ID.fullmatch(value), "COORD_ID")


def _bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(_bytes(value)).hexdigest()


def initialize(*, owner, at, rolling_attempts, independently_verified_ledger_sha,
               public_head, independently_verified_public_head_sha):
    """Explicit bootstrap with caller-verified complete previous 24h ledger.

    public_head must be the actually confirmed public hash, as_of, and historic
    source high water; use None only for independently verified never-published.
    A digest is a binding, *not* evidence verification. Caller must verify both.
    """
    _require(owner in OWNERS, "COORD_OWNER")
    _proof(independently_verified_ledger_sha)
    _proof(independently_verified_public_head_sha)
    now = _time(at)
    entries = []
    for item in rolling_attempts:
        _require(set(item) == {"at", "credits"}, "COORD_ATTEMPT_SCHEMA")
        t, credits = _time(item["at"]), item["credits"]
        _require(now-timedelta(hours=24) < t <= now and type(credits) is int and credits > 0,
                 "COORD_ATTEMPT_HISTORY")
        entries.append({"at": t.isoformat(), "credits": credits})
    entries.sort(key=lambda e: e["at"])
    if public_head is not None:
        _require(set(public_head) == {"sha", "as_of", "source_high_water"}, "COORD_PUBLIC_HEAD")
        _proof(public_head["sha"])
        _require(_time(public_head["as_of"]) <= now, "COORD_PUBLIC_HEAD_TIME")
        for k, v in public_head["source_high_water"].items():
            _id(k)
            _require(_time(v) <= _time(public_head["as_of"]), "COORD_WATERMARK")
    return {
        "schema": "GDT_HYBRID_COORDINATION_V1", "generation": 0, "owner": owner,
        "updated_at": now.isoformat(), "active": None, "completed_runs": [],
        "attempts": entries, "ledger_bootstrap_sha": independently_verified_ledger_sha,
        "public_bootstrap_sha": independently_verified_public_head_sha,
        "public_head": deepcopy(public_head), "publication_pending": None,
        "last_handoff": None
    }


def _advance(state, at):
    _require(state.get("schema") == "GDT_HYBRID_COORDINATION_V1", "COORD_SCHEMA")
    now = _time(at)
    _require(now >= _time(state["updated_at"]), "COORD_CLOCK_REVERSED")
    s = deepcopy(state)
    s["updated_at"] = now.isoformat()
    s["generation"] += 1
    s["attempts"] = [x for x in s["attempts"] if _time(x["at"]) > now-timedelta(hours=24)]
    return s, now


def _active(state, actor, run_id):
    _require(actor in OWNERS and actor == state["owner"], "COORD_WRONG_OWNER")
    _require(state["active"] == {"owner": actor, "run_id": run_id}, "COORD_WRONG_RUN")


def begin(state, *, actor, run_id, at):
    s, _ = _advance(state, at)
    _id(run_id)
    _require(actor in OWNERS and actor == s["owner"], "COORD_WRONG_OWNER")
    _require(s["active"] is None and s["publication_pending"] is None, "COORD_ALREADY_ACTIVE")
    _require(run_id not in s["completed_runs"], "COORD_DUPLICATE_RUN")
    s["active"] = {"owner": actor, "run_id": run_id}
    return s


def reserve(state, *, actor, run_id, credits, at):
    """Reserve credits before a single API request; failures also consume."""
    s, now = _advance(state, at)
    _active(s, actor, run_id)
    _require(type(credits) is int and 0 < credits <= MINUTE_LIMIT, "COORD_CREDITS")
    minute = sum(x["credits"] for x in s["attempts"] if _time(x["at"]) > now-timedelta(minutes=1))
    rolling = sum(x["credits"] for x in s["attempts"])
    _require(minute+credits <= MINUTE_LIMIT, "COORD_MINUTE_BUDGET")
    _require(rolling+credits <= ROLLING_LIMIT, "COORD_ROLLING_BUDGET")
    s["attempts"].append({"at": now.isoformat(), "credits": credits})
    return s


def finish(state, *, actor, run_id, at):
    s, _ = _advance(state, at)
    _active(s, actor, run_id)
    _require(s["publication_pending"] is None, "COORD_UNCERTAIN_PUBLICATION")
    s["active"] = None
    s["completed_runs"].append(run_id)
    return s


def handoff(state, *, actor, new_owner, at, stopped_job_proof_sha,
            verified_usage_proof_sha, unaccounted_rolling_credits):
    """Owner relinquishes explicitly after verified stopped process and usage.

    No TTL takeover: an expired heartbeat does not prove that I/O stopped.
    Caller must independently verify actual old process stop and reconciled
    provider/local budget ledger; these hashes merely bind those receipts.
    """
    s, _ = _advance(state, at)
    _require(actor == s["owner"] and actor in OWNERS and new_owner in OWNERS
             and actor != new_owner, "COORD_HANDOFF_OWNER")
    _require(s["active"] is None and s["publication_pending"] is None, "COORD_HANDOFF_BUSY")
    _proof(stopped_job_proof_sha)
    _proof(verified_usage_proof_sha)
    _require(type(unaccounted_rolling_credits) is int and unaccounted_rolling_credits >= 0,
             "COORD_USAGE_UNKNOWN")
    if unaccounted_rolling_credits:
        # Conservative: unknown individual attempt times are charged now.
        s["attempts"].append({"at": s["updated_at"], "credits": unaccounted_rolling_credits})
    s["owner"] = new_owner
    s["last_handoff"] = {"from": actor, "to": new_owner, "at": s["updated_at"],
                         "stopped_job_proof_sha": stopped_job_proof_sha,
                         "verified_usage_proof_sha": verified_usage_proof_sha,
                         "unaccounted_rolling_credits": unaccounted_rolling_credits}
    return s


def claim_publication(state, *, actor, run_id, at, verified_previous, verified_candidate,
                      actual_public_head_receipt_sha):
    """Claim one public export after independent license+head validation.

    Callers must use the original publication verifier and a trusted read-back.
    The state records only previously approved public metadata and SHA.
    External write not included. Keep pending if outcome uncertain; never retry
    or hand off unsafely on timeout.
    """
    s, now = _advance(state, at)
    _active(s, actor, run_id)
    _proof(actual_public_head_receipt_sha)
    _require(s["publication_pending"] is None, "COORD_PUBLICATION_BUSY")
    old = s["public_head"]
    old_sha = None if old is None else old["sha"]
    _require((verified_previous is None and old is None) or
             (verified_previous is not None and old is not None and
              verified_previous.content_sha256 == old_sha and
              _utc(verified_previous.payload["as_of"]) == _utc(old["as_of"])),
             "COORD_PUBLIC_HEAD_CHANGED")
    decision = check_order(verified_previous, verified_candidate,
                           expected_previous_sha=old_sha, initial_publication=old is None)
    if decision == "DUPLICATE_DO_NOT_PUBLISH":
        return state, decision
    candidate_time, rows = _validate(verified_candidate)
    _require(candidate_time <= now, "COORD_FUTURE_PUBLICATION")
    water = {} if old is None else deepcopy(old["source_high_water"])
    for (instrument, lane), time in rows.items():
        key = f"{instrument}:{lane}"
        _id(key)
        if time is not None:
            _require(key not in water or time >= _time(water[key]), "COORD_SOURCE_WATERMARK_REGRESSION")
            water[key] = time.isoformat()
    s["publication_pending"] = {
        "run_id": run_id, "owner": actor, "old_sha": old_sha,
        "candidate_head": {"sha": verified_candidate.content_sha256,
                           "as_of": candidate_time.isoformat(), "source_high_water": water},
        "actual_public_head_receipt_sha": actual_public_head_receipt_sha
    }
    return s, "CLAIM_REQUIRES_CANONICAL_CAS_AND_PUBLICATION_RECEIPT"


def confirm_publication(state, *, actor, run_id, at, verified_external_head_sha,
                        independently_verified_delivery_receipt_sha):
    s, _ = _advance(state, at)
    _active(s, actor, run_id)
    p = s["publication_pending"]
    _require(p is not None and p["run_id"] == run_id and p["owner"] == actor,
             "COORD_PUBLICATION_NOT_CLAIMED")
    _require(verified_external_head_sha == p["candidate_head"]["sha"], "COORD_PUBLICATION_HEAD_UNPROVEN")
    _proof(independently_verified_delivery_receipt_sha)
    s["public_head"] = p["candidate_head"]
    s["publication_pending"] = None
    s["last_publication_receipt_sha"] = independently_verified_delivery_receipt_sha
    return s


class LocalCAS:
    """One real owner-only POSIX directory, atomic local CAS and fsync only.

    Suitable for local serialization/reference testing. NOT a distributed lock
    and not transferable across two host filesystems. No I/O adapter is wired.
    """
    def __init__(self, directory):
        self.path = Path(directory)
        st = self.path.stat()
        _require(self.path.is_absolute() and self.path.resolve() == self.path
                 and stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid()
                 and stat.S_IMODE(st.st_mode) == 0o700, "COORD_PRIVATE_DIR")
        self.state_path = self.path / "state.json"
        self.lock_path = self.path / ".lock"

    def _read(self):
        try:
            fd = os.open(self.state_path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            _require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid()
                     and stat.S_IMODE(st.st_mode) == 0o600 and st.st_nlink == 1, "COORD_STATE_MODE")
            # A canonical state pin authenticates exact immutable wire bytes,
            # not an ambiguous parse that silently discards duplicate keys or
            # permits unreviewed reformatting after restore. LocalCAS itself
            # is the sole writer and always persists _bytes(new).
            raw=f.read()
            def unique(pairs):
                out={}
                for k,v in pairs:
                    _require(k not in out,"COORD_STATE_DUPLICATE_KEY")
                    out[k]=v
                return out
            value=json.loads(raw,object_pairs_hook=unique)
            _require(isinstance(value,dict) and
                     value.get("schema")=="GDT_HYBRID_COORDINATION_V1",
                     "COORD_STATE_SCHEMA")
            _require(raw==_bytes(value),"COORD_STATE_NONCANONICAL_BYTES")
            return value

    def compare_exchange(self, expected_sha, transition: Callable):
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "r+b") as lock:
            st = os.fstat(lock.fileno())
            _require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid()
                     and stat.S_IMODE(st.st_mode) == 0o600 and st.st_nlink == 1, "COORD_LOCK_MODE")
            fcntl.flock(lock, fcntl.LOCK_EX)
            old = self._read()
            current_sha = None if old is None else digest(old)
            _require(expected_sha == current_sha, "COORD_CAS_CONFLICT")
            new = transition(old)
            _require(isinstance(new, dict) and new.get("schema") == "GDT_HYBRID_COORDINATION_V1",
                     "COORD_CAS_SCHEMA")
            _require(old is None or new["generation"] == old["generation"]+1,
                     "COORD_CAS_GENERATION")
            fd, temp = tempfile.mkstemp(prefix=".state-", dir=self.path)
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(_bytes(new))
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(temp, self.state_path)
                directory_fd = os.open(self.path, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
                _require(self._read() == new, "COORD_CAS_READBACK")
            finally:
                if os.path.exists(temp):
                    os.unlink(temp)
            return new, digest(new)

    def read(self):
        """Atomic file snapshot; every write still requires CAS."""
        result = self._read()
        return result, None if result is None else digest(result)
