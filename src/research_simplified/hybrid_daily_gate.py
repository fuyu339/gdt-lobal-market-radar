"""Offline 08:30 Adelaide dispatch/readiness gate; no network, keys or prices.

The output is a diagnostic preview, not a market report or publication receipt.
A fresh authenticated source runtime, canonical cross-host ownership and an
independent distribution-rights/publication verifier must precede live use.
"""
from __future__ import annotations
import argparse
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Australia/Adelaide")
TARGET = time(8, 30)
CATCHUP_END = time(10, 30)
SCHEMA = "GDT_DAILY_READINESS_V1"
BLOCKERS = ("REAL_SOURCE_OWNER_UNVERIFIED", "CLOUD_PRIVATE_CUSTODY_UNVERIFIED",
            "CROSS_HOST_LEASE_NOT_ACTIVATED", "PUBLIC_MARKET_DISTRIBUTION_UNVERIFIED")


def _utc(stamp: datetime) -> datetime:
    if not isinstance(stamp, datetime) or stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("AWARE_CLOCK_REQUIRED")
    return stamp.astimezone(timezone.utc)


def target_utc(day: date) -> datetime:
    return datetime.combine(day, TARGET, ZONE).astimezone(timezone.utc)


def plan(now: datetime, *, last_verified_report_day: date | None = None,
         state_verified: bool = False) -> dict:
    """No scheduler event time is allowed to masquerade as actual run time."""
    now = _utc(now)
    local = now.astimezone(ZONE)
    day = local.date()
    target = target_utc(day)
    if state_verified and last_verified_report_day is not None:
        if (not isinstance(last_verified_report_day, date)
                or isinstance(last_verified_report_day, datetime)
                or last_verified_report_day > day):
            raise ValueError("INVALID_CANONICAL_DAY")
    elif last_verified_report_day is not None:
        raise ValueError("UNVERIFIED_CANONICAL_DAY")
    if last_verified_report_day == day:
        phase = "ALREADY_REPORTED_DO_NOT_DUPLICATE"
    elif local.time() < TARGET:
        phase = "EARLY_DO_NOT_RUN"
    elif local.time() >= CATCHUP_END:
        phase = "MISSED_WINDOW_DO_NOT_BACKDATE"
    elif not state_verified:
        phase = "DUE_CANONICAL_STATE_UNKNOWN"
    else:
        phase = "DUE_BLOCKED_LIVE_PREREQUISITES"
    missed = (None if not state_verified or last_verified_report_day is None else
              max(0, (day-last_verified_report_day).days - 1))
    return {
        "schema": SCHEMA, "scope": "OFFLINE_READINESS_ONLY",
        "actual_checked_utc": now.isoformat(), "report_day_adelaide": day.isoformat(),
        "target_utc": target.isoformat(), "state": phase,
        "prior_unreported_calendar_days": missed,
        "calendar": "EVERY_CALENDAR_DAY_MARKET_FRESHNESS_SEPARATE",
        "actual_market_run": "NOT_RUN", "actual_publication": "NOT_RUN",
        "market_candidate_count": None, "requests": 0, "credential_accesses": 0,
        "blockers": list(BLOCKERS), "M5": "LOCKED",
    }


def preview_bytes(receipt: dict) -> bytes:
    """Public status-only whitelist, not a renderer for price/strategy data.

    Reconstruct the only admitted receipt from fixed fields and independently
    check every value. No arbitrary HTML/JSON nesting, symbol, numeric quote,
    score, raw price, private summary or free-form user content is accepted.
    """
    if not isinstance(receipt, dict) or set(receipt) != {
        "schema","scope","actual_checked_utc","report_day_adelaide","target_utc",
        "state","prior_unreported_calendar_days","calendar","actual_market_run",
        "actual_publication","market_candidate_count","requests","credential_accesses",
        "blockers","M5"
    }:
        raise ValueError("PUBLIC_STATUS_FIELDS_REJECTED")
    checked = datetime.fromisoformat(receipt["actual_checked_utc"])
    day = _utc(checked).astimezone(ZONE).date()
    phase = receipt["state"]
    missed = receipt["prior_unreported_calendar_days"]
    # Dry-run receipts may not claim a real previous publication; fixed statuses
    # below are derived solely from the clock, not caller-supplied authority.
    if missed is not None or phase not in {
        "EARLY_DO_NOT_RUN", "MISSED_WINDOW_DO_NOT_BACKDATE",
        "DUE_CANONICAL_STATE_UNKNOWN"
    } or receipt != plan(checked):
        raise ValueError("PUBLIC_STATUS_VALUE_REJECTED")
    # Dates, time and controlled state are generated above, never free-form.
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<title>雷达离线就绪检查（非市场日报）</title><h1>雷达离线就绪检查</h1>'
        '<p>此页仅用于工程诊断。未读取市场行情、未执行交易机会扫描、未发布日报。'
        '不能据此认定没有市场机会。</p>'
        f'<p>Adelaide 日期：{day.isoformat()}；目标：08:30。</p>'
        f'<p>实际检查时钟（UTC）：{_utc(checked).isoformat()}。</p>'
        f'<p>状态：{phase}；行情运行：NOT_RUN；实际发布：NOT_RUN。</p>'
        '<p>阻断：真实行情所有者、云端私人保存、跨端互斥、公开市场衍生数据许可尚未验证。</p>'
        '<p>M5：LOCKED。此文件不应部署到正式 Pages。</p></html>'
    ).encode()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("check", "preview"))
    p.add_argument("--at", help="explicit synthetic test clock; omitted uses actual wall clock")
    p.add_argument("--output", type=Path, help="new file for non-public diagnostic preview")
    a = p.parse_args(argv)
    receipt = plan(datetime.fromisoformat(a.at) if a.at else datetime.now(timezone.utc))
    # Mark simulated clock outside the whitelist rather than misreport it
    # as actual operator time. A simulated receipt cannot generate HTML.
    if a.at:
        receipt["scope"] = "SIMULATED_CLOCK_OFFLINE_ONLY"
        receipt["simulated_checked_utc"] = receipt.pop("actual_checked_utc")
        if a.command == "preview":
            p.error("preview requires real wall clock")
    if a.command == "preview":
        if a.output is None:
            p.error("preview requires --output")
        data = preview_bytes(receipt)
        with a.output.open("xb") as f:
            f.write(data)
        receipt["preview_sha256"] = hashlib.sha256(data).hexdigest()
    elif a.output is not None:
        p.error("--output applies only to preview")
    print(json.dumps(receipt, ensure_ascii=False, allow_nan=False))
    return 3  # offline check cannot authorize a full market run


if __name__ == "__main__":
    raise SystemExit(main())
