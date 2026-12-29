"""Pure current G12 proximity arithmetic, without private research transport."""
from math import isfinite
from types import SimpleNamespace
from src.production.structure import position_C
def _finite(v):
    return type(v)in(int,float) and isfinite(v)

def proximity(*,lower,upper,role,price,low,high,atr,is_yield=False):
    """Original §11.3/§16/structure screen, current touch only, correct side."""
    if (role not in ('support','resistance')or type(is_yield)is not bool
        or not all(_finite(x) and x>0 for x in (lower,upper,price,low,high))
        or lower>upper or low>price or high<price):raise ValueError('G12_PROXIMITY_INPUT')
    # position_C is the original distance/denominator implementation.
    d=position_C(SimpleNamespace(zone_lower=lower,zone_upper=upper),price,atr,is_yield=is_yield)
    over=(price<lower if role=='support'else price>upper)
    touch=low<=upper and high>=lower
    near_pct=d['distance_pct'] is not None and d['distance_pct']<=5
    near_atr=d['distance_atr'] is not None and d['distance_atr']<=3
    status='INVALID_ADVERSE_CLOSE'if over else'OBSERVED_PROXIMITY'if near_pct or near_atr or touch else'OUTSIDE_OR_UNPROVED_PROXIMITY'
    # Distinguish definitively outside from missing ATR in the OR rule.
    known_outside=(d['distance_atr'] is not None and (is_yield or d['distance_pct'] is not None) and not near_pct and not near_atr and not touch and not over)
    return {'status':status,'approach':not over and bool(near_pct or near_atr or touch),
            'known_outside':known_outside,'adverse_close':over,'current_bar_touches':touch,
            'price_zone_relation':'BELOW'if price<lower else'ABOVE'if price>upper else'INSIDE_OR_BOUNDARY',
            'distance':d['distance'],'distance_pct':d['distance_pct'],'distance_atr':d['distance_atr'],
            'percent_pass':near_pct,'atr_pass':near_atr,'price_reference':price}

