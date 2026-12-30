"""Synthetic calendar edges only; no source/market authority."""
from copy import deepcopy
from hashlib import sha256
import json,unittest
from unittest.mock import patch
import pandas as pd
from src.production.structure import formal_current_freshness as m
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest,Blocked
from src.production.data.storage import digest

Z='a'*64
UTC={'contract_version':'BINANCE_SPOT_REST_DEFAULT_UTC_BOUNDARIES_V1'}
NATIVE={'contract_version':'V2_PINNED_NATIVE_FX_CALENDAR_V1'}
def iso(v):return pd.Timestamp(v,tz='UTC').isoformat()
def row(a,b,kind='BAR',due=None,status='FORMING'):
    return {'start':iso(a),'end':iso(b),'kind':kind,'due_at':None if due is None else iso(due),
            'publication_status':status,'reference':'calendar-review-example'}
def ev(x,pin=None):
    b=json.dumps(x).encode();return m.CurrentFreshnessEvidence(b,pin or sha256(b).hexdigest())
def fixture(delay=False):
    decision='2026-12-15 12:01';market='2026-12-15 08:00' if delay else '2026-12-15 12:00'
    closes={'MN':'2026-12-01','W1':'2026-12-14','D1':'2026-12-15','H4':market}
    rr={'MN':[row('2026-12-01','2027-01-01',due='2027-01-01')],
        'W1':[row('2026-12-14','2026-12-21',due='2026-12-21')],
        'D1':[row('2026-12-15','2026-12-16',due='2026-12-16')],
        'H4':[row('2026-12-15 12:00','2026-12-15 16:00',due='2026-12-15 16:00')]}
    if delay:rr['H4'].insert(0,row('2026-12-15 08:00','2026-12-15 12:00',due='2026-12-15 12:02',status='PENDING_PUBLICATION'))
    x={'schema':m.SCHEMA,'config_hash':Z,'source_contract_sha256':Z,'source_snapshot_id':'reviewed-snapshot-example','instrument_id':'G15','source_id':'binance_spot_rest','market_as_of':iso(market),'analysis_at':iso(decision),'reviewed_at':iso(decision),'independent_review_reference':'review-contract-example','official_calendar_url':'https://example.invalid/calendar','official_publication_url':'https://example.invalid/publication','historical_calendar_sha256':None,'source_prefix_digests':dict.fromkeys(m.PERIODS,Z),'source_availability_digests':dict.fromkeys(m.PERIODS,Z),'periods':{tf:{'last_observed_close':iso(closes[tf]),'revision_review_reference':'review-revision-example','tail':rr[tf]}for tf in m.PERIODS}}
    return x,{'last_observed':{k:iso(v)for k,v in closes.items()},'market':iso(market),'decision':iso(decision),'contract':UTC}
class CurrentFreshnessTest(unittest.TestCase):
    def test_crypto_forming_exact_boundaries_and_non_actual(self):
        x,k=fixture();r=m.verify_schedule_component(ev(x),**k);self.assertEqual(r['status'],'LATEST_COMPLETE_SUPPORTED_BY_CURRENT_REVIEW');self.assertTrue(r['latest_complete_supported']);self.assertIsNone(r['actual_latest_market_verified']);self.assertFalse(r['source_authority_verified']);self.assertEqual(set(r['periods']),set(m.PERIODS))
        wrong=deepcopy(x);wrong['periods']['W1']['tail'][0]['end']=iso('2026-12-22');self.assertEqual(m.verify_schedule_component(ev(wrong),**k)['status'],'CURRENT_SCHEDULE_COMPONENT_UNKNOWN')
        wrong=deepcopy(x);wrong['periods']['H4']['tail'][0]['kind']='CLOSED';wrong['periods']['H4']['tail'][0].update(due_at=None,publication_status='NOT_APPLICABLE');self.assertEqual(m.verify_schedule_component(ev(wrong),**k)['status'],'CURRENT_SCHEDULE_COMPONENT_UNKNOWN')
    def test_verified_publication_delay_distinct_from_due_missing(self):
        x,k=fixture(True);r=m.verify_schedule_component(ev(x),**k);self.assertEqual(r['status'],'EXPECTED_PUBLICATION_DELAY');self.assertTrue(r['latest_legal_available_supported']);self.assertFalse(r['latest_complete_supported']);self.assertIsNone(r['actual_latest_market_verified'])
        x['periods']['H4']['tail'][0]['due_at']=iso('2026-12-15 12:01');r=m.verify_schedule_component(ev(x),**k);self.assertEqual(r['status'],'MISSING_EXPECTED_COMPLETE_BAR');self.assertFalse(r['latest_legal_available_supported'])
        x['periods']['H4']['tail'][0].update(due_at=iso('2026-12-15 12:05'),publication_status='PUBLISHED');self.assertEqual(m.verify_schedule_component(ev(x),**k)['status'],'MISSING_EXPECTED_COMPLETE_BAR')
    def test_native_explicit_closure_not_inferred_missing(self):
        x,k=fixture();x['instrument_id']='G18';x['source_id']='reviewed_fx';k['contract']=NATIVE
        x['periods']['H4']['tail']=[row('2026-12-15 12:00','2026-12-15 16:00','CLOSED',None,'NOT_APPLICABLE')]
        r=m.verify_schedule_component(ev(x),**k);self.assertEqual(r['periods']['H4']['status'],'CLOSED_LATEST_COMPLETE');self.assertTrue(r['latest_complete_supported']);self.assertFalse(r['source_authority_verified'])
        x['periods']['H4']['tail']=[];self.assertEqual(m.verify_schedule_component(ev(x),**k)['status'],'CURRENT_SCHEDULE_COMPONENT_UNKNOWN')
    def test_unpinned_stale_review_revision_reference_and_source_block(self):
        x,k=fixture();self.assertEqual(m.verify_schedule_component(ev(x,'0'*64),**k)['status'],'CURRENT_SCHEDULE_COMPONENT_UNKNOWN')
        stale=deepcopy(x);stale['reviewed_at']=iso('2026-12-15 12:00');self.assertEqual(m.verify_schedule_component(ev(stale),**k)['status'],'CURRENT_SCHEDULE_COMPONENT_UNKNOWN')
        missing=deepcopy(x);missing['periods']['H4']['revision_review_reference']='';self.assertEqual(m.verify_schedule_component(ev(missing),**k)['status'],'CURRENT_SCHEDULE_COMPONENT_UNKNOWN')
        request=ActualAttentionRequest('not-real-database',x['source_snapshot_id'],x['instrument_id'],'H4',k['market'],k['decision'])
        config,matrix=[{},{}],{'rows':[]};x['config_hash']=digest([*config,matrix])
        with patch.object(m,'load_config',return_value=config),patch.object(m,'load_matrix',return_value=matrix),patch.object(m,'_approved_current_source',side_effect=Blocked('EXACT_DATED_FORMAL_PRIVATE_SOURCE_GRANT_MISSING'))as src:
            denied=m.verify_actual_current_freshness(request,ev(x));self.assertEqual(denied['status'],'EXACT_DATED_FORMAL_PRIVATE_SOURCE_GRANT_MISSING');self.assertIsNone(denied['actual_latest_market_verified']);src.assert_called_once()
        with patch.object(m,'_approved_current_source')as src:
            rejected=m.verify_actual_current_freshness(request,None);self.assertEqual(rejected['status'],'CURRENT_FRESHNESS_NOT_INDEPENDENTLY_REGISTERED');src.assert_not_called()
    def test_canonical_official_reference_cannot_be_swapped(self):
        x,k=fixture();request=ActualAttentionRequest('not-real-database',x['source_snapshot_id'],x['instrument_id'],'H4',k['market'],k['decision'])
        config,matrix=[{},{}],{'rows':[]};x['config_hash']=digest([*config,matrix]);contract={**UTC,'official_reference':'https://example.invalid/exact-configured-reference'};x['source_contract_sha256']=digest(contract)
        # Independent test double only verifies that wrong URL cannot pass;
        # it never supplies or claims actual underlying frames or rights.
        with patch.object(m,'load_config',return_value=config),patch.object(m,'load_matrix',return_value=matrix),patch.object(m,'_approved_current_source',return_value=({},x['source_id'],contract)),patch.object(m,'_utc_nested_prefix_receipt')as nested:
            wrong=m.verify_actual_current_freshness(request,ev(x))
            self.assertEqual(wrong['status'],'CURRENT_SOURCE_CONTRACT_MISMATCH');self.assertIsNone(wrong['actual_latest_market_verified']);nested.assert_not_called()
