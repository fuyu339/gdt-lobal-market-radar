"""Deterministic prospective native calendar contract; no source grant or actual data."""
import json,tempfile,unittest
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
import pandas as pd
from src.production.structure.formal_native_fx_calendar import (NativeFXCalendarEvidence,canonical_contract,parse_registered,
    exact_h4_nesting,expected_starts,SCHEMA)
from src.production.data.storage import digest
from src.production.integration import formal_v2_transport as t
from tests.test_formal_v2_transport import pa_packet,raw

def fixture():
    # Independent fixture calendar declares two H4 trading intervals each
    # scheduled weekday, explicit night/weekend closures, no actual FX prices.
    asset={'instrument_id':'FUTURE-FX','asset_class':'FX','symbol':'EUR/USD','timezone':'America/New_York',
           'price_unit':'USD/EUR','source_candidates':['prospective_fx']}
    source='prospective_fx';source_config={'sources':{source:{'formal_native_fx_calendars':{asset['instrument_id']:{
            'timezone':asset['timezone'],'price_unit':asset['price_unit'],'contract_id':'FX_SPOT','adjustment_type':'NONE',
            'official_reference':'https://example.invalid/calendar-reference'}}}}}
    config=[{'instruments':[asset]},source_config];matrix={'rows':[]}
    c=canonical_contract(asset,source,source_config);start=pd.Timestamp('2026-12-01',tz='UTC');cut=pd.Timestamp('2027-01-01',tz='UTC')
    decision=cut+pd.Timedelta(minutes=1);schedule={k:[] for k in ('MN','W1','D1','H4')}
    def row(s,e):return [str(s),str(e),s.date().isoformat()]
    cursor=start;closures=[]
    for d in pd.date_range(start,cut-pd.Timedelta(days=1),freq='D'):
        if d.weekday()>=5:continue
        a=d+pd.Timedelta(hours=4);b=d+pd.Timedelta(hours=8);e=d+pd.Timedelta(hours=12)
        if cursor<a:closures.append([str(cursor),str(a),'independent-reviewed-session-closure-example'])
        schedule['H4']+=[row(a,b),row(b,e)];schedule['D1'].append(row(d,d+pd.Timedelta(days=1)));cursor=e
    closures.append([str(cursor),str(cut),'independent-reviewed-session-closure-example'])
    for d in pd.date_range(pd.Timestamp('2026-12-07',tz='UTC'),cut-pd.Timedelta(days=7),freq='7D'):
        schedule['W1'].append(row(d,d+pd.Timedelta(days=7)))
    schedule['MN']=[row(start,cut)]
    packet={'schema':SCHEMA,'config_hash':digest([*config,matrix]),'contract':c,'source_snapshot_id':'separate-approved-source-snapshot',
      'cutoff':str(cut),'decision_at':str(decision),'reviewed_at':str(cut),'independent_review_reference':'independent-review-contract-example',
      'coverage_start':str(start),'periods':schedule,'h4_closures':closures}
    return packet,dict(asset=asset,source_id=source,config=config,matrix=matrix,snapshot_id=packet['source_snapshot_id'],market=cut,decision=decision)

def evidence(packet,pin=None):
    b=json.dumps(packet).encode()
    return NativeFXCalendarEvidence(b,pin or sha256(b).hexdigest())

def frames(schedule):
    out={}
    for tf,rows in schedule['rows'].items():
        out[tf]=pd.DataFrame([{'instrument_id':schedule['contract']['instrument_id'],'source_id':schedule['contract']['source_id'],
          'timeframe':tf,'timezone':schedule['contract']['timezone'],'price_unit':schedule['contract']['price_unit'],
          'contract_id':'FX_SPOT','adjustment_type':'NONE','bar_start':s,'bar_end':e,'trade_date':d,
          'open':1.,'high':1.1,'low':.9,'close':1.} for s,e,d in rows],index=pd.DatetimeIndex(e for _,e,_ in rows))
    return out

class TestNativeFXCalendar(unittest.TestCase):
    def test_calendar_cannot_add_legal_source_grant(self):
        from src.production.structure import formal_obstacle_v2_source as src
        from dataclasses import replace
        p,kw=fixture()
        asset={**kw['asset'],'required_execution':['D1','H4']}
        config=[{'instruments':[asset]},kw['config'][1]]
        q=src.ActualAttentionRequest('not-a-real-database',kw['snapshot_id'],asset['instrument_id'],'D1',kw['market'],kw['decision'])
        with patch.object(src,'load_config',return_value=config),patch.object(src,'load_matrix',return_value={'rows':[]}),patch.object(src,'_read_approved') as read:
            with self.assertRaisesRegex(ValueError,'EXACT_DATED_FORMAL_PRIVATE_SOURCE_GRANT_MISSING'):
                src._approved_current_source(q,kw['market'],kw['decision'],lambda *a,**k:None,native_calendar=evidence(p))
            read.assert_not_called()
        print('NATIVE_FX_INDEPENDENT_CALENDAR_NEVER_ADDS_SOURCE_RIGHTS')

    def test_independent_calendar_exact_h4_with_explicit_closure(self):
        p,kw=fixture();s=parse_registered(evidence(p),**kw);f=frames(s)
        self.assertTrue(exact_h4_nesting(f,s))
        self.assertEqual(len(expected_starts(f['H4'],'H4',s)),46)
        missing=f.copy();missing['H4']=f['H4'].iloc[1:]
        self.assertFalse(exact_h4_nesting(missing,s))
        wrong=f.copy();wrong['D1']=f['D1'].copy();wrong['D1'].iloc[0,wrong['D1'].columns.get_loc('high')]=1.2
        self.assertFalse(exact_h4_nesting(wrong,s))
        wrong=f.copy();wrong['H4']=f['H4'].copy();wrong['H4'].iloc[0,wrong['H4'].columns.get_loc('trade_date')]='2026-12-02'
        self.assertFalse(exact_h4_nesting(wrong,s))
        print('NATIVE_FX_SYNTHETIC_NATIVE_CLOSURES_AND_NESTING_OK_NOT_ACTUAL')

    def test_missing_closure_wrong_scope_wrong_pin_or_unconfigured_rejected(self):
        p,kw=fixture()
        with self.assertRaisesRegex(ValueError,'TRUST_PIN_MISMATCH'):parse_registered(evidence(p,'0'*64),**kw)
        with self.assertRaisesRegex(ValueError,'SOURCE_CONFIG_OR_SNAPSHOT_MISMATCH'):parse_registered(evidence(p),**dict(kw,snapshot_id='different'))
        with self.assertRaisesRegex(ValueError,'SOURCE_CONFIG_OR_SNAPSHOT_MISMATCH'):parse_registered(evidence(p),**dict(kw,matrix={'rows':['changed']}))
        with self.assertRaisesRegex(ValueError,'COVERAGE_GAP_OR_OVERLAP'):parse_registered(evidence(dict(p,h4_closures=p['h4_closures'][1:])),**kw)
        with self.assertRaisesRegex(ValueError,'CANONICAL_SOURCE_CONTRACT_MISSING'):
            parse_registered(evidence(p),**dict(kw,config=[kw['config'][0],{'sources':{}}]))
        self.assertTrue(p['contract']['formal_eligible'] is False)
        print('NATIVE_FX_PIN_SCOPE_CLOSURE_AND_CONFIG_NEGATIVES_OK')

    def test_transport_calendar_not_registered_rejected_before_source(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root=Path(tmp);p,_,_=pa_packet()
            p['lane']='ACTUAL_REVIEW_ONLY';p['universe']['root']['lane']='ACTUAL_REVIEW_ONLY'
            p.update(clocks={'prior':{},'signal':{}},current_source_snapshot_id='snapshot',registry_scope='review',
                     market_as_of=p['universe']['root']['market_as_of'],analysis_at=p['as_of'],current_calendar_file='calendar.json')
            def write(name,b):
                q=root/name;q.write_bytes(b);q.chmod(0o600)
            packet=raw(p);write('request.json',packet);write('source.sqlite',b'');write('registry.sqlite',b'');write('calendar.json',b'{}')
            base={'packet_sha256':sha256(packet).hexdigest(),'reviews':{'prior':'a'*64,'signal':'b'*64}}
            def trust(pin):write('trust.json',raw({'schema':t.TRUST_SCHEMA,'requests':{'request.json':pin}}))
            trust(base)
            with patch.object(t,'_approved_current_source') as source:
                with self.assertRaisesRegex(ValueError,'FORMAL_NATIVE_CALENDAR_UNREGISTERED'):
                    with t.load_actual_evidence(root):pass
                source.assert_not_called()
                trust({**base,'calendars':{'current':'c'*64,'prior':'d'*64,'signal':'e'*64}})
                with self.assertRaisesRegex(ValueError,'FORMAL_NATIVE_CALENDAR_UNREGISTERED'):
                    with t.load_actual_evidence(root):pass
                source.assert_not_called()
        print('NATIVE_FX_TRANSPORT_NO_SELF_PIN_OR_UNREGISTERED_SOURCE')
