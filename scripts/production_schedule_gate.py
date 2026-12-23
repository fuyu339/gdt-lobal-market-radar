"""Use Adelaide local time, automatically accounting for ACDT/ACST.

GitHub Actions scheduled runs are UTC and may be delayed. Candidate cron
hours 22:00 and 23:00 UTC represent 08:30 Adelaide (summer and winter
respectively); a scheduled dispatcher should skip the off-season trigger.
Do not activate production schedule before the user-requested formal acceptance.
"""
from datetime import datetime, UTC
from zoneinfo import ZoneInfo
import argparse

ADELAIDE=ZoneInfo('Australia/Adelaide')

def scheduled_slot(start_utc: datetime) -> bool:
    if start_utc.tzinfo is None:
        raise ValueError("timezone-aware UTC timestamp required")
    local=start_utc.astimezone(ADELAIDE)
    return local.hour==8 and local.minute==30

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--scheduled-utc',required=True,help="Scheduled UTC event timestamp (not actual delayed start)")
    args=parser.parse_args()
    print('RUN' if scheduled_slot(datetime.fromisoformat(args.scheduled_utc.replace('Z','+00:00'))) else 'SKIP')

if __name__=='__main__':main()
