"""Daily timing and acceptance evidence contract, without market I/O or publication.

A publication clock is first independently read back, never scheduler time.
This module has no live evidence verifier; production must supply one bound
to trusted runner and publication receipts, not caller-supplied attestations.
"""
from __future__ import annotations
from datetime import date, datetime, timedelta, timezone
import argparse
import json
import re
from .hybrid_daily_gate import ZONE, target_utc, plan

STATUSES = {"FAILED_BEFORE_SCAN", "SCAN_FAILED", "PUBLICATION_BLOCKED",
            "PUBLICATION_UNCONFIRMED", "PUBLISHED_READBACK_VERIFIED"}
_HEX = re.compile(r"[0-9a-f]{64}\Z")


def _utc(stamp):
    if not isinstance(stamp, str):
        raise ValueError("RUN_CLOCK_REQUIRED")
    value = datetime.fromisoformat(stamp)
    if value.tzinfo is None:
        raise ValueError("RUN_CLOCK_AWARE_REQUIRED")
    return value.astimezone(timezone.utc)


def validate_timing(row):
    """Validate normalized clocks only; no assertion of real provenance."""
    if not isinstance(row, dict) or set(row) != {
        "run_id", "report_day", "planned_target_utc", "started_utc",
        "finished_utc", "publication_readback_utc", "status", "receipt_sha256",
        "lane"
    }:
        raise ValueError("RUN_TIMING_SCHEMA")
    if row["lane"] not in {"ACTUAL", "SYNTHETIC"} or row["status"] not in STATUSES:
        raise ValueError("RUN_TIMING_STATUS")
    if (not isinstance(row["run_id"], str) or not row["run_id"] or
            not isinstance(row["receipt_sha256"], str) or
            _HEX.fullmatch(row["receipt_sha256"]) is None):
        raise ValueError("RUN_TIMING_BINDING")
    day = date.fromisoformat(row["report_day"])
    target = target_utc(day)
    start = _utc(row["started_utc"])
    finish = _utc(row["finished_utc"])
    if (_utc(row["planned_target_utc"]) != target or
            start.astimezone(ZONE).date() != day or finish < start):
        raise ValueError("RUN_TIMING_ORDER")
    readback = row["publication_readback_utc"]
    if row["status"] == "PUBLISHED_READBACK_VERIFIED":
        published = _utc(readback)
        if published < finish or published < target or published.astimezone(ZONE).date() != day:
            raise ValueError("RUN_PUBLICATION_CLOCK_ORDER")
    elif readback is not None:
        raise ValueError("RUN_PUBLICATION_UNCONFIRMED_CLOCK")
    else:
        published = None
    return {"report_day":day.isoformat(), "status": row["status"],
            "start_offset_seconds":(start-target).total_seconds(),
            "work_interval_seconds":(finish-start).total_seconds(),
            "publication_confirmed_delay_seconds":None if published is None else
            (published-target).total_seconds()}


def audit(rows, *, through: date, independently_verify=None):
    """Seven/thirty consecutive calendar days ending at an explicit date.

    A production callback must independently authenticate canonical job
    completion, exact public head, first observed delivery clock and binding
    SHA; return True only after verification. Default no verifier is blocked.
    Synthetic rows are never eligible for actual acceptance.
    """
    if type(through) is not date:
        raise ValueError("RUN_ACCEPTANCE_DAY_REQUIRED")
    accepted = {}
    attempts = {}
    seen = set()
    for row in rows:
        timing = validate_timing(row)
        day = date.fromisoformat(timing["report_day"])
        if day > through or row["run_id"] in seen:
            raise ValueError("RUN_ACCEPTANCE_DUPLICATE_OR_FUTURE")
        seen.add(row["run_id"])
        attempts.setdefault(day, []).append(row["status"])
        if (row["lane"] != "ACTUAL" or independently_verify is None or
                independently_verify(row) is not True):
            continue
        if row["status"] == "PUBLISHED_READBACK_VERIFIED":
            if day in accepted:
                raise ValueError("RUN_ACCEPTANCE_DUPLICATE_PUBLICATION")
            accepted[day] = timing
    streak = 0
    day = through
    while day in accepted:
        streak += 1
        day -= timedelta(days=1)
    return {"schema":"GDT_DAILY_TIMING_ACCEPTANCE_V1",
            "verified_consecutive_days":streak,
            "initial_7_days": "PASS" if streak >= 7 else "NOT_PROVEN",
            "long_term_30_days": "PASS" if streak >= 30 else "NOT_PROVEN",
            "through_adelaide":through.isoformat(),
            "days_with_observed_attempts":len(attempts),
            "latest_verified_timing":accepted.get(through),
            "independent_verifier":"NOT_REGISTERED" if independently_verify is None else "CALLER_ADAPTER",
            "M5":"LOCKED"}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("status",))
    p.parse_args(argv)
    now = datetime.now(timezone.utc)
    today = now.astimezone(ZONE).date()
    receipt = audit([],through=today)
    print(json.dumps(receipt | {"readiness": plan(now)["state"],
          "actual_market_run":"NOT_RUN","actual_publication":"NOT_RUN",
          "credential_accesses":0,"API_calls":0}, allow_nan=False))
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
