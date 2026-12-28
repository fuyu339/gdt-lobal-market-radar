"""Bounded current H4 §12.3 density reconstruction, not formal registry.

Reuses exact independent original formation prefixes and frozen one-retest
audit. Current private nominal clock only, no inferred historical vintage.
Only formations within the existing 31-root G replay window are audited.
"""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import pandas as pd
from .hybrid_nonhorizontal_roles import _bind,_proof
from .hybrid_math import _stamp
from src.production.structure.density_auxiliary_role import (
    audit_density_auxiliary_role,density_auxiliary_role_receipt_hash_bound,ROLE_STATUS)


def _derived_zone(z,offset):
    dates=tuple(pd.Timestamp(x)+offset for x in z.anchor_dates)
    zid=sha256((z.timeframe+"|unknown|density|"+repr(tuple(map(str,dates)))).encode()).hexdigest()[:20]
    return replace(z,zone_id=zid,anchor_dates=dates,created_at=pd.Timestamp(z.created_at)+offset,
                   confirmed_at=pd.Timestamp(z.confirmed_at)+offset)


def density_roles_at(cache,index,*,synthetic):
    if synthetic is not True:raise ValueError('DENSITY_PUBLIC_SYNTHETIC_ONLY')
    scope=cache.scope;f=cache.frame;labels,h=_bind(f,scope,synthetic)
    if scope.timeframe!='H4':return [],{'DENSITY_FINER_NESTED_SOURCE_UNPROVED':1}
    if not 19<=index<len(f):raise ValueError('DENSITY_ROOT')
    start=max(20,len(f)-31);prefix=f.iloc[:index+1]
    offset=pd.Timedelta(hours=4);ends=prefix.index+offset
    t=prefix[['open','high','low','close','is_closed']].copy(deep=True)
    t.index=ends;t['bar_start']=prefix.index;t['bar_end']=ends;t['instrument_id']=scope.instrument_id
    t['source_id']=scope.source_id;t['timeframe']='H4'
    expected=tuple(_stamp(x) for x in ends);market=expected[-1]
    counts=Counter();proved=[];seen=Counter()
    # Minimum possible departure+later independent confirmed pivot
    # requires at least four subsequent completed bars.
    for k in range(start,index-3):
        rows=cache.root(k)[0][0]
        for item in rows:
            if item['method']!='density':continue
            counts['DENSITY_ORIGINAL_PREFIX_GEOMETRY']+=1
            z=item['zone']
            if item['geometry'] is not True or item['anchor'] is not True or z.kind!='unknown' or z.created_idx!=k or z.confirmed_idx!=k:
                counts['DENSITY_ORIGINAL_NEUTRAL_IDENTITY_UNKNOWN']+=1;continue
            lo,hi=float(z.zone_lower),float(z.zone_upper)
            if not lo<=float(prefix.close.iloc[k])<=hi:
                counts['DENSITY_INITIAL_CLOSE_OUTSIDE']+=1;continue
            first=next((j for j in range(k+1,index+1) if prefix.close.iloc[j]<lo or prefix.close.iloc[j]>hi),None)
            if first is None or first+3>index:
                counts['DENSITY_NO_COMPLETE_POST_BREAK_RETEST_WINDOW']+=1;continue
            side='support' if prefix.close.iloc[first]>hi else 'resistance'
            if any(v<lo if side=='support' else v>hi for v in prefix.close.iloc[first+1:]):
                counts['DENSITY_ADVERSE_CLOSE_NO_RESURRECTION']+=1;continue
            # Necessary retest geometry only, never grants role; the
            # original audit must independently prove pivot and reaction.
            if not any(lo<=float(prefix.iloc[j].low if side=='support' else prefix.iloc[j].high)<=hi
                       and (prefix.close.iloc[j]>hi if side=='support' else prefix.close.iloc[j]<lo)
                       for j in range(first+1,index-1)):
                counts['DENSITY_NO_INDEPENDENT_RETEST_GEOMETRY']+=1;continue
            dz=_derived_zone(z,offset)
            r=audit_density_auxiliary_role(t,t,dz,expected_bar_ends=expected,expected_finest_bar_ends=expected,
                frozen_at=dz.created_at,market_as_of=market,decision_at=market,instrument_id=scope.instrument_id,
                source_id=scope.source_id,lane='AUTHORIZED_DEVELOPMENT_RECONSTRUCTION')
            counts['DENSITY_FROZEN_ONE_RETEST_AUDITS']+=1
            if r.get('status')!=ROLE_STATUS or not density_auxiliary_role_receipt_hash_bound(r) or r.get('role_early_prefix_verified') is not True:
                counts['DENSITY_STRICT_PROOF_UNAVAILABLE']+=1;continue
            known=r['research_auxiliary_role_known_at'];ledger=r['current_reaction_ledger'];ids=r['current_reaction_event_ids']
            if (r['raw_zone_id']!=dz.zone_id or r['research_auxiliary_direction']!=side or not ledger
                or len(ledger)!=len(ids) or len(set(ids))!=len(ids) or r['adverse_boundary_times']
                or r['formation_index']!=k or r['departure_index']!=first
                or r['formation_actual_known_at'] is not None or r['departure_actual_known_at'] is not None
                or known is None or _stamp(known)>market
                or tuple(float(v).hex() for v in r['frozen_geometry'])!=(lo.hex(),hi.hex())):
                counts['DENSITY_SOURCE_OR_RETTEST_TRANSPORT_UNPROVED']+=1;continue
            # Proof ID is based on original neutral identity (stable
            # through unchanged geometry); no independent registry claim.
            key=(str(dz.zone_id),dz.zone_version,tuple(dz.anchor_dates),lo.hex(),hi.hex(),side)
            seen[key]+=1
            proved.append((key,_proof(scope,prefix,dz,'density',side,known,ids,None,source_label=labels[index])))
            counts['DENSITY_STRICT_CURRENT_NOMINAL_ROLE_PROVED']+=1
    return [p for key,p in proved if seen[key]==1],dict(counts)
