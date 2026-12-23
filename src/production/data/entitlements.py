"""Explicit three-purpose entitlement gate. No fuzzy source matching, implicit grants,
or quality override. Published matrix is rights evidence only, not a price dataset.
"""
from __future__ import annotations
import argparse,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
PURPOSES=('PRIVATE_HISTORICAL_RESEARCH','PRIVATE_DAILY_RADAR','PUBLIC_REPORT')
KINDS=('MARKET_OHLC','REFERENCE_ONLY','IDENTITY_ONLY')
# Historical research only means local computation on an already legitimately
# obtained historical file. Acquisition, retention and public use do not follow.
ALIASES={
 'histdata_m1':'histdata','histdata_ny17_bid_m1_diagnostic':'histdata','histdata_ny17_bid_m1_union_diagnostic':'histdata',
 'histdata_ny17_bid_d1':'histdata','histdata_tick_202507':'histdata',
 'fxcm_legacy':'fxcm','dukascopy_bid':'dukascopy','dukascopy_legacy':'dukascopy',
 'eastmoney_d1':'eastmoney','eastmoney_fx':'eastmoney','yahoo_chart':'yahoo',
 'binance_spot_rest':'binance','binance_spot_archive':'binance','binance_vision':'binance',
 'treasury_daily_reference':'treasury','treasury_reference':'treasury',
 'ecb_reference':'ecb','sse_public_reference':'sse','sse_szse_disclosure':'sse',
 'biquote_candidate':'biquote','biquote':'biquote','ashareapi':'ashareapi','tradingview':'tradingview',
 'eia_spot_reference':'eia','eia_reference':'eia'
}
# Scope, explicit grant by data kind, and minimum missing dependency. Unknown
# source keys remain blocked rather than deriving entitlement from a name.
POLICY={
'histdata':('histdata_ny17_bid_m1_diagnostic','MARKET_OHLC',('SUPPORTED_LIMITED','UNKNOWN','UNKNOWN'),'Official obtained private historical files only; current automated feed/report grant + public derived grant + broker calendar/quote identity'),
'fxcm':('fxcm_legacy','MARKET_OHLC',('UNKNOWN','UNKNOWN','UNKNOWN'),'Archive-specific EULA and complete licensed historical/current quote coverage'),
'dukascopy':('dukascopy_legacy','MARKET_OHLC',('UNKNOWN','DENIED','DENIED'),'Written or specific API entitlement; no legacy automated fetch or requester-pays'),
'eastmoney':('eastmoney','MARKET_OHLC',('UNKNOWN','UNKNOWN','UNKNOWN'),'Upstream data owner automated/storage/current/derived entitlement'),
'yahoo':('yahoo_chart','MARKET_OHLC',('UNKNOWN','UNKNOWN','UNKNOWN'),'Documented API and upstream data license'),
'binance':('binance_vision','MARKET_OHLC',('DENIED','UNKNOWN','UNKNOWN'),'Specific AI processor/retention, use and public-derived permission; no raw archive'),
'treasury':('treasury_reference','REFERENCE_ONLY',('SUPPORTED_LIMITED','SUPPORTED_LIMITED','SUPPORTED_LIMITED'),'Exact yield OHLC source separate; official dated reference only with attribution'),
'ecb':('ecb_reference','REFERENCE_ONLY',('SUPPORTED_LIMITED','SUPPORTED_LIMITED','SUPPORTED_LIMITED'),'Market-pair OHLC source separate; label reference/derived attribution'),
'eia':(None,'REFERENCE_ONLY',('SUPPORTED_LIMITED','SUPPORTED_LIMITED','SUPPORTED_LIMITED'),'Exact futures/contract source separate; cash reference only, exclude third-party content'),
'sse':('sse_public_reference','IDENTITY_ONLY',('SUPPORTED_LIMITED','UNKNOWN','UNKNOWN'),'Authorized exchange price feed, adjustment/premium/volume and audience permissions'),
'ashareapi':('ashareapi','MARKET_OHLC',('UNKNOWN','UNKNOWN','DENIED'),'Upstream authorization and exact adjustment/corporate action + archive rights'),
'biquote':('biquote','MARKET_OHLC',('UNKNOWN','UNKNOWN','UNKNOWN'),'Upstream quote license + one provider lineage, NY17 boundaries, spot identity'),
'tradingview':(None,'MARKET_OHLC',('DENIED','DENIED','DENIED'),'No automated research/database/report use under documented display/MCP terms; separate written licensed market-data route only')
}
EXTRA_EVIDENCE={
'eia':['https://www.eia.gov/about/copyrights_reuse.php','https://www.eia.gov/dnav/pet/hist/RWTCD.htm','https://www.eia.gov/dnav/pet/hist/RBRTEd.htm'],
'tradingview':['https://www.tradingview.com/mcp/docs/','https://www.tradingview.com/policies/']}
def load_matrix(path=None):
    return json.loads(Path(path or ROOT/'config/source_use_matrix.json').read_text())
def build_matrix(config_root=None):
    root=Path(config_root or ROOT/'config');assets=json.loads((root/'production_instruments.json').read_text())['instruments']; catalog={r['source_key']:r for r in json.loads((root/'source_entitlement_catalog.json').read_text())['records']}
    rows=[]
    for asset in assets:
        iid,cls=asset['instrument_id'],asset['asset_class'];sources=set(asset.get('source_candidates',[]))|{'tradingview'}
        if cls in ('FX','METAL_SPOT'):
            sources|={'histdata_ny17_bid_m1_diagnostic','histdata_ny17_bid_m1_union_diagnostic','biquote_candidate','fxcm_legacy'}
            if cls=='FX':sources.add('ecb_reference')
        if iid=='G04':sources.add('histdata_tick_202507')
        if cls=='ETF':sources|={'sse_public_reference','sse_szse_disclosure','ashareapi','futu_openapi','tushare_fund_daily','joinquant'}
        if cls=='FUTURE' and iid in ('G14','R06'):sources.add('eia_spot_reference')
        for source in sorted(sources):
            canonical=ALIASES.get(source,source)
            entry=POLICY.get(canonical,(None,'MARKET_OHLC',('UNKNOWN',)*3,'Obtain exact provider identity, source license and independently validate quality'))
            key,kind,states,dep=entry;evidence=catalog.get(key,{})
            # Audits only support specific archived products/identity. Scope
            # of hypothetical pairs with a provider remains not verified.
            specific_historical = canonical=='histdata' and iid in ('G04','G08','G11') and (source!='histdata_ny17_bid_m1_union_diagnostic' or iid=='G04') and (source!='histdata_tick_202507' or iid=='G04')
            if canonical=='histdata' and not specific_historical:states=('UNKNOWN',states[1],states[2])
            # ECB reference rows are not guaranteed all pair identities.
            if canonical=='ecb' and cls!='FX':states=('UNKNOWN',)*3
            purposes={p:{'rights_state':state,'scope':('OBTAINED_ARCHIVE_DIAGNOSTIC_ONLY' if canonical=='histdata' and state=='SUPPORTED_LIMITED' else ('ATTRIBUTED_REFERENCE_ONLY' if kind=='REFERENCE_ONLY' and state=='SUPPORTED_LIMITED' else ('IDENTITY_REFERENCE_ONLY' if kind=='IDENTITY_ONLY' and state=='SUPPORTED_LIMITED' else 'NO_GRANT')))} for p,state in zip(PURPOSES,states)}
            rows.append({'instrument_id':iid,'symbol':asset['symbol'],'asset_class':cls,'source_id':source,'canonical_source':canonical,'data_kind':kind,'purposes':purposes,'raw_publication_allowed':False,'automatic_acquisition_allowed':canonical in ('ecb','treasury'),'formal_quality_status':'NOT_QUALIFIED','source_evidence_urls':evidence.get('evidence_urls',EXTRA_EVIDENCE.get(canonical,[])),'minimum_external_dependency':dep})
    return {'version':'2026-12-22-v1','purposes':list(PURPOSES),'asset_count':len(assets),'rows':rows,'note':'Conservative exact-pair registry. Rights permission never certifies quality, source identity/freshness/coverage or execution. No current formal OHLC grant. Reference and diagnostic never enter formal ranking.'}
def evaluate(matrix,instrument_id,source_id,purpose,*,data_kind='MARKET_OHLC',already_obtained_authorized=False,diagnostic=False,quality_passed=False,attribution=False,raw_publication=False,automatic_acquisition=False):
    if purpose not in PURPOSES or data_kind not in KINDS:raise ValueError('Unknown purpose or data kind')
    rows=[r for r in matrix['rows'] if r['instrument_id']==instrument_id and r['source_id']==source_id]
    if len(rows)!=1:return {'allowed':False,'formal_eligible':False,'reason':'UNREGISTERED_OR_DUPLICATE_PAIR'}
    row=rows[0];p=row['purposes'][purpose]
    def deny(reason):return {'allowed':False,'formal_eligible':False,'reason':reason,'rights_state':p['rights_state']}
    if p['rights_state']!='SUPPORTED_LIMITED':return deny('BLOCKED_PERMISSION_'+p['rights_state'])
    if data_kind!=row['data_kind']:return deny('DATA_KIND_MISMATCH')
    if raw_publication and row.get('raw_publication_allowed') is not True:return deny('ACTION_NOT_GRANTED')
    if automatic_acquisition and row.get('automatic_acquisition_allowed') is not True:return deny('ACTION_NOT_GRANTED')
    if p['scope']=='OBTAINED_ARCHIVE_DIAGNOSTIC_ONLY':
        if purpose!='PRIVATE_HISTORICAL_RESEARCH' or not already_obtained_authorized or not diagnostic:return deny('ARCHIVE_DIAGNOSTIC_SCOPE_REQUIRED')
        return {'allowed':True,'formal_eligible':False,'reason':'PRIVATE_HISTORICAL_DIAGNOSTIC_ONLY'}
    if p['scope'] in ('ATTRIBUTED_REFERENCE_ONLY','IDENTITY_REFERENCE_ONLY'):
        if not attribution:return deny('ATTRIBUTION_REQUIRED')
        return {'allowed':True,'formal_eligible':False,'reason':p['scope']}
    if p['scope']=='FORMAL_OHLC_EXPLICIT_GRANT' and data_kind=='MARKET_OHLC':
        if quality_passed is not True or row.get('formal_quality_status')!='QUALIFIED':return deny('BLOCKED_QUALITY')
        return {'allowed':True,'formal_eligible':True,'reason':'EXPLICIT_SCOPE_AND_QUALITY_PASSED'}
    return deny('QUALITY_AND_EXPLICIT_FORMAL_GRANT_REQUIRED')
def verify_public_entitlements(payload,matrix=None):
    """Actual release-boundary check; caller must separately validate export schema,
    snapshot binding, dated exact dataset grants and public dependency recomputation.
    Synthetic library tests need not impersonate licensed production providers.
    """
    matrix=load_matrix() if matrix is None else matrix
    for row in payload["asset_rows"]:
        for item_key,kind in (("market","MARKET_OHLC"),("reference","REFERENCE_ONLY")):
            bundle=row[item_key]
            if bundle["status"]!="COMPUTED":continue
            prov=bundle["provenance"]
            verdict=evaluate(matrix,row["instrument_id"],prov["source_id"],"PUBLIC_REPORT",data_kind=kind,
                quality_passed=(prov.get("quality_grade") in ("S","A","B") and prov.get("necessary_checks")==[True]*5),attribution=bool(prov.get("attribution_label") and prov.get("attribution_url")))
            if not verdict["allowed"] or (kind=="MARKET_OHLC" and not verdict["formal_eligible"]):
                raise ValueError("PUBLIC_SOURCE_USE_MATRIX_BLOCKED:"+verdict["reason"])
    return True
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',default='config/source_use_matrix.json');args=p.parse_args();matrix=build_matrix();Path(args.out).write_text(json.dumps(matrix,ensure_ascii=False,indent=2)+'\n');print('assets',matrix['asset_count'],'asset-source pairs',len(matrix['rows']))
