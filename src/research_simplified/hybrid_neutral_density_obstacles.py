"""Private V2 neutral Ch29 density obstacle subset from existing exact cache.
No geometry re-scan, role conversion, A point, formal clock, score or target grant.
"""
from .hybrid_math import digest,_stamp

NEUTRAL_SCOPE='CURRENT_CONDITIONAL_NEUTRAL_DENSITY_BOTH'

def role_scope(method,role):
    if method=='density':return NEUTRAL_SCOPE if role=='both' else None
    if role not in ('support','resistance'):return None
    if method=='horizontal':return 'CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL'
    if method in ('trendline','channel'):return 'CURRENT_CONDITIONAL_DYNAMIC_PROJECTION'
    return None

def opposing(row,direction_role):
    return row.get('role')==direction_role or (row.get('method')=='density' and row.get('role')=='both')

def exact_neutral_density(frame,row,exact_rows,identity,source_frame_sha):
    """Only private neutral raw obstacle; not directional §12.3, formal A or fusion."""
    try:
        z=row['zone'];lo=float(z.zone_lower);hi=float(z.zone_upper)
        if (row['method']!='density' or row['geometry']is not True or row['anchor']is not True or z.kind!='unknown' or not 0<lo<hi or not frame.index.is_unique or not frame.index.is_monotonic_increasing):return None
        anchors=tuple(int(frame.index.get_loc(t))for t in z.anchor_dates)
        if len(anchors)<6 or len(set(anchors))!=len(anchors) or tuple(sorted(anchors))!=anchors or any(not 0<=i<len(frame) for i in anchors):return None
        matches=[v for v in exact_rows if v[0]=='unknown' and tuple(v[3])==anchors]
        if len(matches)!=1 or tuple(float(v).hex()for v in matches[0][1:3])!=(lo.hex(),hi.hex()):return None
        if any(not frame['is_closed'].eq(True).iloc[i] or not lo<=float(frame.iloc[i].close)<hi for i in anchors):return None
        evidence={'scope':NEUTRAL_SCOPE,'source_frame_sha256':source_frame_sha,'identity':identity,'bounds':[lo,hi],
                  'anchors':tuple((_stamp(frame.index[i]),float(frame.iloc[i].close).hex())for i in anchors),'market_label':_stamp(frame.index[-1]),'formal':None,'score_authority':False}
        return {'method':'density','identity':identity,'role':'both','bounds':[lo,hi],'proof_id':digest(evidence),'role_scope':NEUTRAL_SCOPE,'formal':None}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):return None
