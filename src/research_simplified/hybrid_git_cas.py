"""Git ref CAS for one bounded metadata ledger; no market or publication I/O.

Actual network access is off by default. The local bare-Git mode is for
engineering tests and cannot be used to authorize real API requests. A
production deployment must separately authenticate its actors and verify
repository ACL, source rights, public metadata approval and trusted clocks.
"""
from __future__ import annotations

from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import uuid
from typing import Callable

from . import hybrid_coordination as c

REF = "refs/heads/gdt-coordination/v1"
FILE = "coordination.json"
REPO = "https://github.com/fuyu339/gdt-lobal-market-radar.git"
MAX_BYTES = 1_000_000
OID = re.compile(r"^[0-9a-f]{40}$")
RUN = re.compile(r"^(cloud|mac)-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{2}$")
WATER = re.compile(r"^(?:[GA][0-9]{2}|SYNTHETIC):(market|reference)$")
FIELDS = {"schema", "generation", "owner", "updated_at", "active", "completed_runs",
          "attempts", "ledger_bootstrap_sha", "public_bootstrap_sha", "public_head",
          "publication_pending", "last_handoff"}


def require(ok, code):
    if not ok:
        raise ValueError(code)


def exact(value, fields):
    require(isinstance(value, dict) and set(value) == fields, "GIT_CAS_FIELDS")


def proof(value):
    require(isinstance(value, str) and c.HEX.fullmatch(value), "GIT_CAS_PROOF")


def actor(owner):
    require(owner in c.OWNERS, "GIT_CAS_OWNER")


def stamp(t):
    require(c._utc(t) == t, "GIT_CAS_TIME_CANONICAL")


def run_id(value):
    require(isinstance(value, str) and RUN.fullmatch(value), "GIT_CAS_RUN_ID")


def integer(n):
    require(type(n) is int and n >= 0, "GIT_CAS_INTEGER")


def head(value):
    exact(value, {"sha", "as_of", "source_high_water"})
    proof(value["sha"])
    stamp(value["as_of"])
    require(isinstance(value["source_high_water"], dict), "GIT_CAS_WATERMARK")
    for key, value_time in value["source_high_water"].items():
        require(WATER.fullmatch(key), "GIT_CAS_WATERMARK")
        stamp(value_time)
        require(value_time <= value["as_of"], "GIT_CAS_WATERMARK_TIME")


def encode_metadata(state):
    """Reject undeclared fields and unconstrained strings before Git writes."""
    require(isinstance(state, dict), "GIT_CAS_STATE")
    require(set(state) in (FIELDS, FIELDS | {"last_publication_receipt_sha"}), "GIT_CAS_FIELDS")
    require(state["schema"] == "GDT_HYBRID_COORDINATION_V1", "GIT_CAS_SCHEMA")
    integer(state["generation"])
    actor(state["owner"])
    stamp(state["updated_at"])
    for key in ("ledger_bootstrap_sha", "public_bootstrap_sha"):
        proof(state[key])
    require(isinstance(state["completed_runs"], list), "GIT_CAS_RUN_LIST")
    for value in state["completed_runs"]:
        run_id(value)
    require(len(state["completed_runs"]) == len(set(state["completed_runs"])), "GIT_CAS_DUPLICATE_RUN")
    active = state["active"]
    if active is not None:
        exact(active, {"owner", "run_id"})
        actor(active["owner"])
        run_id(active["run_id"])
        require(active["owner"] == state["owner"]
                and active["run_id"].startswith(active["owner"]+"-")
                and active["run_id"] not in state["completed_runs"], "GIT_CAS_ACTIVE")
    require(isinstance(state["attempts"], list), "GIT_CAS_ATTEMPTS")
    start = c._time(state["updated_at"])
    for item in state["attempts"]:
        exact(item, {"at", "credits"})
        stamp(item["at"])
        integer(item["credits"])
        require(item["credits"] > 0 and 0 <= (start-c._time(item["at"])).total_seconds() < 86400,
                "GIT_CAS_ATTEMPT")
    pub = state["public_head"]
    if pub is not None:
        head(pub)
    pending = state["publication_pending"]
    if pending is not None:
        exact(pending, {"run_id", "owner", "old_sha", "candidate_head", "actual_public_head_receipt_sha"})
        require(active is not None and pending["run_id"] == active["run_id"]
                and pending["owner"] == active["owner"], "GIT_CAS_PENDING")
        require(pending["old_sha"] == (None if pub is None else pub["sha"]), "GIT_CAS_PENDING_HEAD")
        head(pending["candidate_head"])
        proof(pending["actual_public_head_receipt_sha"])
    last = state["last_handoff"]
    if last is not None:
        exact(last, {"from", "to", "at", "stopped_job_proof_sha", "verified_usage_proof_sha",
                     "unaccounted_rolling_credits"})
        actor(last["from"]); actor(last["to"]); stamp(last["at"])
        require(last["from"] != last["to"] and last["to"] == state["owner"], "GIT_CAS_HANDOFF")
        proof(last["stopped_job_proof_sha"]); proof(last["verified_usage_proof_sha"])
        integer(last["unaccounted_rolling_credits"])
    if "last_publication_receipt_sha" in state:
        proof(state["last_publication_receipt_sha"])
    data = c._bytes(state)
    require(len(data) <= MAX_BYTES, "GIT_CAS_SIZE")
    return data


@dataclass(frozen=True)
class Snapshot:
    state: dict | None
    oid: str | None
    sha256: str | None


@dataclass(frozen=True)
class Receipt:
    snapshot: Snapshot
    backend: str
    may_authorize_actual_io: bool = False


class GitCAS:
    """Dedicated one-file ref. Non-force push; conflict or uncertainty stops.

    Production caller must independently attest the exact repo/ref/remote
    authentication and owner authority. Even successful compare_exchange
    returns a receipt, never permission to call providers or publish.
    """
    def __init__(self, clone: Path, *, test_local_bare=False, production_reviewed=False):
        self.clone = Path(clone).resolve(strict=True)
        self.test_local = test_local_bare
        require(test_local_bare != production_reviewed, "GIT_CAS_MODE")
        require((self.clone/".git").is_dir(), "GIT_CAS_DEDICATED_CLONE")
        # Clone is separate, owner-only; its .git/lock never enters metadata.
        require((self.clone.stat().st_mode & 0o777) == 0o700 and self.clone.stat().st_uid == os.getuid(),
                "GIT_CAS_PRIVATE_CLONE")
        remote = self._ok("remote", "get-url", "origin").decode().strip()
        push = self._ok("remote", "get-url", "--push", "origin").decode().strip()
        require(remote == push, "GIT_CAS_REMOTE_MISMATCH")
        if test_local_bare:
            path = Path(remote)
            require(path.is_absolute() and path.resolve() == path and path.is_dir(), "GIT_CAS_LOCAL_REMOTE")
            check = subprocess.run(["git", "-C", str(path), "rev-parse", "--is-bare-repository"],
                                   capture_output=True, check=False, timeout=10)
            require(check.returncode == 0 and check.stdout.strip() == b"true", "GIT_CAS_LOCAL_BARE")
        else:
            require(remote == REPO, "GIT_CAS_REPO_SCOPE")

    def _invoke(self, *args, data=None):
        # Do not forward caller's Git trace/env redirections or echo subprocess
        # output/errors. Native secure credential helper may still be configured.
        env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GIT_NO_REPLACE_OBJECTS"] = "1"
        try:
            return subprocess.run(
                ["git", "-C", str(self.clone), "-c", "core.hooksPath=/dev/null",
                 "-c", "user.name=GDT Coordination", "-c", "user.email=coordination@invalid",
                 *args], input=data, capture_output=True, check=False, env=env, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("GIT_CAS_COMMAND_UNCERTAIN") from None

    def _ok(self, *args, data=None):
        result = self._invoke(*args, data=data)
        require(result.returncode == 0, "GIT_CAS_COMMAND_UNCERTAIN")
        return result.stdout

    def _remote_oid(self):
        r = self._invoke("ls-remote", "--exit-code", "--refs", "origin", REF)
        if r.returncode == 2 and not r.stdout.strip():
            return None
        require(r.returncode == 0, "GIT_CAS_REMOTE_UNKNOWN")
        parts = r.stdout.decode().strip().split("\t")
        require(len(parts) == 2 and parts[1] == REF and OID.fullmatch(parts[0]), "GIT_CAS_REMOTE_REF")
        return parts[0]

    def _state(self, oid):
        tree = self._ok("ls-tree", oid).decode().strip().split("\t")
        require(len(tree) == 2 and tree[1] == FILE
                and re.fullmatch(r"100644 blob [0-9a-f]{40}", tree[0]), "GIT_CAS_TREE")
        obj = oid+":"+FILE
        size = int(self._ok("cat-file", "-s", obj))
        require(0 < size <= MAX_BYTES, "GIT_CAS_SIZE")
        data = self._ok("show", obj)
        state = json.loads(data)
        require(encode_metadata(state) == data, "GIT_CAS_NONCANONICAL")
        # Validate a linear parent with a metadata-only tree (or an explicit
        # generation-zero orphan root). No merge/private tree allowed.
        parents = self._ok("rev-list", "--parents", "-n", "1", oid).decode().split()
        require(parents[0] == oid and len(parents) == (1 if state["generation"] == 0 else 2),
                "GIT_CAS_PARENT")
        if len(parents) == 2:
            p = parents[1]
            parent_tree = self._ok("ls-tree",p).decode().strip().split("\t")
            require(len(parent_tree)==2 and parent_tree[1]==FILE
                    and re.fullmatch(r"100644 blob [0-9a-f]{40}",parent_tree[0]), "GIT_CAS_PARENT_TREE")
            parent_obj=p+":"+FILE
            parent_size=int(self._ok("cat-file","-s",parent_obj))
            require(0<parent_size<=MAX_BYTES,"GIT_CAS_PARENT_SIZE")
            parent_data=self._ok("show",parent_obj)
            parent=json.loads(parent_data)
            require(encode_metadata(parent)==parent_data and parent["generation"]+1==state["generation"],
                    "GIT_CAS_GENERATION")
        return Snapshot(state, oid, hashlib.sha256(data).hexdigest())

    def read(self):
        oid = self._remote_oid()
        if oid is None:
            return Snapshot(None,None,None)
        self._ok("fetch","--no-tags","origin",REF)
        fetched = self._ok("rev-parse","FETCH_HEAD").decode().strip()
        require(fetched == oid and self._remote_oid() == oid, "GIT_CAS_READ_RACE")
        return self._state(oid)

    def compare_exchange(self, expected: Snapshot, transition: Callable, *, bootstrap=False):
        # Serialize process access to this disposable clone; the actual
        # cross-node exclusion is the remote ref's atomic fast-forward check.
        lock = self.clone/".git"/"gdt-coordination.lock"
        fd = os.open(lock,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"r+b") as f:
            fcntl.flock(f,fcntl.LOCK_EX)
            return self._compare_exchange(expected,transition,bootstrap=bootstrap)

    def _compare_exchange(self, expected, transition, *, bootstrap):
        old = self.read()
        require((expected.oid,expected.sha256)==(old.oid,old.sha256), "GIT_CAS_CONFLICT")
        require(bootstrap == (old.state is None), "GIT_CAS_BOOTSTRAP")
        new = transition(old.state)
        data = encode_metadata(new)
        require(new["generation"] == (0 if old.state is None else old.state["generation"]+1),
                "GIT_CAS_GENERATION")
        blob = self._ok("hash-object","-w","--stdin",data=data).decode().strip()
        tree = self._ok("mktree",data=f"100644 blob {blob}\t{FILE}\n".encode()).decode().strip()
        args = ["commit-tree",tree]
        if old.oid is not None:
            args += ["-p",old.oid]
        commit_message = f"GDT coordination metadata transition {uuid.uuid4().hex}\n".encode()
        commit = self._ok(*args,data=commit_message).decode().strip()
        require(OID.fullmatch(commit), "GIT_CAS_COMMIT")
        # The commit's sole parent is the actual read head. A sibling commit
        # cannot fast-forward a concurrently changed ref; no --force (+).
        result = self._invoke("push","--porcelain","origin",f"{commit}:{REF}")
        require(result.returncode == 0, "GIT_CAS_PUSH_REJECTED_OR_UNCERTAIN")
        confirmed = self.read()
        require(confirmed.oid == commit and confirmed.sha256 == hashlib.sha256(data).hexdigest(),
                "GIT_CAS_READBACK_UNCERTAIN")
        return Receipt(confirmed,"LOCAL_BARE_TEST" if self.test_local else "REVIEW_REQUIRED_REPOSITORY",
                       may_authorize_actual_io=False)
