"""Frozen 69-instrument inventory and next safe directory-only discovery.

No new price provider or scientific lane is admitted here. The exact source
calendar/identity and actual account entitlement remain separate dependencies.
"""
from pathlib import Path
import json

ROOT=Path(__file__).resolve().parents[2]
# Frozen spec v4.2 V1.2 §6.1 and §6.3. Normalize only for crosswalk, not request symbols.
PRIMARY=('EURUSD','GBPUSD','USDJPY','AUDUSD','EURGBP','XAUUSD','510300','159915','512480','513100')
SIX_EXPANSION=('USDCAD','NZDUSD','USDCHF','510500','512100','XAGUSD')

def _norm(s):return s.replace('/','').upper()

def rows():
    values=json.loads((ROOT/'config/production_instruments.json').read_text())['instruments']
    if len(values)!=69 or len({v['instrument_id'] for v in values})!=69:raise ValueError('PERSONAL_CATALOG_ROSTER')
    normalized={_norm(v['symbol']) for v in values}
    if not set(PRIMARY+SIX_EXPANSION)<=normalized:raise ValueError('PERSONAL_CATALOG_SCIENCE_CROSSWALK')
    return tuple(values)

def directory_candidates():
    # Exact pair tokens from the fixed identity registry. No inferred Twelve
    # exchange symbol, no earliest/time_series for unverified source identity.
    out=[]
    for v in rows():
        a=v['instrument_id']
        if a in ('G15','G16'):
            if v['pool']!='global' or v['asset_class']!='CRYPTO_SPOT' or v.get('exchange')!='Binance' or v.get('currency')!='USDT' or v.get('timezone')!='UTC' or _norm(v['symbol'])!=v['provider_symbols'].get('binance') or _norm(v['symbol']) in PRIMARY+SIX_EXPANSION:
                raise ValueError('PERSONAL_CATALOG_CRYPTO_IDENTITY')
            out.append((a,v['symbol']))
    if len(out)!=2:raise ValueError('PERSONAL_CATALOG_CRYPTO_SCOPE')
    return tuple(out)

def index_directory_candidates():
    """Exact configured index label for provider discovery, not a provider mapping."""
    result=[v for v in rows() if v['instrument_id']=='G01']
    if len(result)!=1 or result[0]['symbol']!='DXY' or result[0]['asset_class']!='INDEX' or result[0]['pool']!='global':
        raise ValueError('PERSONAL_INDEX_DIRECTORY_SCOPE')
    return (('G01','DXY'),)

def etf_directory_candidates():
    """Frozen non-science ETF symbol + exchange MIC only; no price rights."""
    out=[];mic={'SSE':'XSHG','SZSE':'XSHE'}
    for v in rows():
        if v['pool']!='etf' or _norm(v['symbol']) in PRIMARY+SIX_EXPANSION:continue
        if v['asset_class']!='ETF' or v.get('currency')!='CNY' or v.get('timezone')!='Asia/Shanghai' or v.get('exchange') not in mic:raise ValueError('PERSONAL_ETF_DIRECTORY_IDENTITY')
        out.append((v['instrument_id'],v['symbol'],mic[v['exchange']]))
    if len(out)!=18:raise ValueError('PERSONAL_ETF_DIRECTORY_SCOPE')
    return tuple(out)


def coverage(active,metadata_statuses=None):
    """Explicit entire roster; ACTIVE denotes scan input scope, not qualification."""
    active=set(active);result=[];metadata_statuses=metadata_statuses or {};etf_ids={x[0] for x in etf_directory_candidates()}
    for v in rows():
        a=v['instrument_id'];n=_norm(v['symbol'])
        if n in PRIMARY+SIX_EXPANSION:reason='NOT_RUN_FROZEN_SCIENTIFIC_SCOPE'
        elif a=='G30':reason='NOT_RUN_FROZEN_G30'
        elif a in active:reason='DAILY_INPUT_SCOPE'
        elif v['pool']=='etf':reason='NOT_RUN_ETF_RIGHTS_UNVERIFIED'
        elif v['pool']=='reserve':reason='NOT_RUN_RESERVE_NOT_ACTIVATED'
        elif a=='G01':reason='METADATA_ONLY_INDEX_PROVIDER_IDENTITY_UNVERIFIED'
        elif a in ('G15','G16'):reason='METADATA_ONLY_PRICE_NOT_RUN_EXCHANGE_CALENDAR_RIGHTS_UNVERIFIED'
        elif a in tuple('G'+str(i) for i in range(31,38)):reason='NOT_RUN_PENDING_PRIVATE_PRICE_RIGHTS_OR_CAPTURE'
        elif v['asset_class']=='YIELD':reason='NOT_RUN_REFERENCE_YIELD_NOT_OHLC'
        elif v['asset_class']=='FUTURE':reason='NOT_RUN_CONTRACT_PROVIDER_RIGHTS_UNVERIFIED'
        else:reason='NOT_RUN_PROVIDER_IDENTITY_CALENDAR_RIGHTS_UNVERIFIED'
        item={'asset':a,'symbol':v['symbol'],'pool':v['pool'],'status':reason}
        if a in etf_ids:item['etf_price_gate']='BLOCKED_BASIC_XSHG_XSHE_PRO_PLUS'
        if a in metadata_statuses and (a in ('G01','G15','G16') or a in ('G31','G32','G33','G34','G35','G36','G37') or a in etf_ids):item['metadata_observation']=metadata_statuses[a]
        result.append(item)
    return result
