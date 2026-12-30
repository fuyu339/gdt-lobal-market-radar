"""Fixed synthetic canonical state proof: 30 bars alone cannot empty seed."""
from datetime import datetime,timedelta,timezone
from src.production.lifecycle import make_event,advance_event
from src.production.lifecycle.recovery import MIN_REPLAY_BARS
start=datetime(2020,1,1,tzinfo=timezone.utc)
e=make_event(instrument='SYNTHETIC_ONLY',timeframe='D1',zone_id='fixture',strategy='PA',direction='long',
             signal_time=start.isoformat(),frozen={'entry':100,'stop':99,'target':101,'entry_style':'breakout'},ttl=3)
first={'bar_end':(start+timedelta(days=1)).isoformat(),'is_closed':True,'open':100,'high':102,'low':98,'close':100}
e=advance_event(e,[first]);assert e['status']=='PATH_UNKNOWN'
for i in range(2,MIN_REPLAY_BARS+3):
    bar={'bar_end':(start+timedelta(days=i)).isoformat(),'is_closed':True,'open':100,'high':100.2,'low':99.8,'close':100}
    e=advance_event(e,[bar])
assert e['age']>MIN_REPLAY_BARS and e['status']=='PATH_UNKNOWN'
assert e['actual_fill'] is None and e['actual_pnl'] is None
print('SYNTHETIC_COUNTEREXAMPLE: unresolved state survives',e['age'],'complete bars; no empty-seed proof')
