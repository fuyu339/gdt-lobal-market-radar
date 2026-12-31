"""Prospective synthetic fixtures, never actual market eligibility or rights."""
import json,unittest
from hashlib import sha256
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import pandas as pd
from src.production.structure import formal_genesis_seed_v2 as g
from src.production.structure.formal_native_fx_calendar import parse_registered
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest
from src.production.integration.current_genesis_input_loader import _calendar
from src.production.data.storage import digest
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.structure.formal_replay import _availability_digests
from tests.test_formal_native_fx_calendar import fixture,evidence,frames

class NativeFXGenesisWiring(unittest.TestCase):
    def setUp(self):
        p,k=fixture()
        k['asset']['required_execution']=['D1','H4']
        # Extend the synthetic independent schedule with trading sessions
        # after first completed MN minimum to test exact inception warmup.
        old=k['market'];new=old+pd.Timedelta(days=7)
        def row(s,e):return [str(s),str(e),s.date().isoformat()]
        last=old
        for d in pd.date_range(old,new-pd.Timedelta(days=1),freq='D'):
            if d.weekday()>=5:continue
            a=d+pd.Timedelta(hours=4);b=d+pd.Timedelta(hours=8);e=d+pd.Timedelta(hours=12)
            p['h4_closures'].append([str(last),str(a),'reviewed-closure'])
            p['periods']['H4'] += [row(a,b),row(b,e)]
            p['periods']['D1'].append(row(d,d+pd.Timedelta(days=1)));last=e
        p['h4_closures'].append([str(last),str(new),'reviewed-closure'])
        # W1 coverage in original fixture ends on Dec28; no partial week
        # closes are invented, but explicitly schedule Dec28-Jan4.
        w=pd.Timestamp('2026-12-28',tz='UTC')
        p['periods']['W1'].append(row(w,w+pd.Timedelta(days=7)))
        k['market']=new;k['decision']=new+pd.Timedelta(minutes=1)
        p['cutoff']=str(new);p['decision_at']=str(k['decision']);p['reviewed_at']=str(new)
        p['config_hash']=digest([*k['config'],k['matrix']])
        self.k=k;self.p=p;self.cal=evidence(p);self.schedule=parse_registered(self.cal,**k)
        self.f=frames(self.schedule)
        for f in self.f.values():
            f['is_closed']=True
            f['published_at']=f.index
            f['retrieved_at']=f.index
            f['revision']=0
        self.req=ActualAttentionRequest('/nonexistent-fixture.sqlite',k['snapshot_id'],k['asset']['instrument_id'],'D1',k['market'],k['decision'])
        self.review={'schema':g.NATIVE_SCHEMA,'config_hash':p['config_hash'],'source_contract_sha256':digest(self.schedule['contract']),
           'instrument_id':self.req.instrument_id,'source_id':k['source_id'],'source_snapshot_id':self.req.snapshot_id,
           'market_as_of':str(k['market']),'decision_at':str(k['decision']),'reviewed_at':str(k['decision']),
           'official_inception_at':p['coverage_start'],'official_inception_url':'https://example.invalid/inception-record',
           'official_inception_document_sha256':'a'*64,'independent_inception_review_reference':'review-envelope-only',
           'earlier_market_nonexistence_review_reference':'review-envelope-only',
           'historical_calendar_sha256':self.cal.independently_registered_sha256,
           'source_prefix_digests':historical_prefix_digests(self.f,k['market']),
           'source_availability_digests':_availability_digests(self.f,k['market'],k['decision'])}
    def test_native_bound_component_full_independent_fixture(self):
        # Synthetic scope only; reduced minimum permits short deterministic
        # fixture. We invoke the exact component, not actual market admission.
        with patch.object(g,'MINIMUM',{k:1 for k in self.f}):
            result=g._native_warmup_bounds(self.f,self.k['asset'],self.p['coverage_start'],self.k['market'],self.schedule)
            self.assertEqual(result['warmup_complete_at'],'2027-01-01T00:00:00+00:00')
            self.assertGreater(pd.Timestamp(result['first_possible_signals']['H4']['first_possible_signal_close']),pd.Timestamp(result['warmup_complete_at']))
            with self.assertRaisesRegex(ValueError,'GENESIS_NATIVE_INCEPTION'):
                g._native_warmup_bounds(self.f,self.k['asset'],pd.Timestamp(self.p['coverage_start'])+pd.Timedelta(days=1),self.k['market'],self.schedule)
            with self.assertRaisesRegex(ValueError,'GENESIS_NATIVE_INCEPTION'):
                g._native_warmup_bounds({**self.f,'H4':self.f['H4'].iloc[1:]},self.k['asset'],self.p['coverage_start'],self.k['market'],self.schedule)
    def test_native_catalogue_calendar_pin_refuses_substitution(self):
        from src.production.integration.current_genesis_input_loader import _catalog_refs,GenesisSourceGroup,NATIVE_CATALOG_SCHEMA
        from src.production.structure.formal_obstacle_v2_materialization import REFERENCE_SCHEMA
        with TemporaryDirectory() as d:
            root=Path(d);root.chmod(0o700)
            def put(name,body):
                q=root/name;q.write_bytes(body);q.chmod(0o600);return sha256(body).hexdigest()
            calpin=put('calendar-role.json',self.cal.raw)
            t=pd.Timestamp('2026-12-01T12:00Z')
            ref={'schema':REFERENCE_SCHEMA,'completion_file':'request-role.json',
                 'instrument_id':self.req.instrument_id,'execution_timeframe':'D1','logical_snapshot_id':'logical',
                 'source_snapshot_id':self.req.snapshot_id,'market_as_of':str(t),'decision_at':str(t),
                 'registry_known_at':str(t),'registry_scope':'scope'}
            item={'reference':ref,'calendar_file':'calendar-role.json','calendar_sha256':calpin}
            idx={'schema':NATIVE_CATALOG_SCHEMA,'references':[item]}
            key=('D1',t.isoformat())
            group=GenesisSourceGroup(self.k['asset'],'logical','x',self.k['decision'],self.k['market'],self.f,
                                     self.req.snapshot_id,root/'absent.sqlite',self.cal)
            def registration():
                return {'catalog_file':'catalog.json','catalog_sha256':put('catalog.json',json.dumps(idx).encode()),'registry_scope':'scope'}
            parsed=_catalog_refs(root,registration(),group,{key:t})
            self.assertEqual(parsed[key][1],self.cal)
            item['calendar_sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'REGISTERED_BYTES_MISMATCH'):
                _catalog_refs(root,registration(),group,{key:t})
            item['calendar_sha256']=calpin;idx['references'].append(item)
            with self.assertRaisesRegex(ValueError,'CATALOG_REFERENCE_SCOPE'):
                _catalog_refs(root,registration(),group,{key:t})
    def test_calendar_not_source_authority_and_unpinned_fails(self):
        raw=json.dumps(self.review).encode();review=g.OfficialMarketInceptionEvidence(raw,sha256(raw).hexdigest())
        # A schema-valid independent-looking fixture still cannot pass future
        # wall clock, absent source database, canonical policy or grant.
        self.assertFalse(g.verify_actual_official_genesis(self.req,review,native_calendar=self.cal)['source_authority_verified'])
        self.assertFalse(g.verify_actual_official_genesis(self.req,review)['source_authority_verified'])
        with TemporaryDirectory() as d:
            p=Path(d)/'calendar-native.json';p.write_bytes(self.cal.raw);p.chmod(0o600)
            self.assertEqual(_calendar(Path(d),p.name,self.cal.independently_registered_sha256),self.cal)
            with self.assertRaisesRegex(ValueError,'REGISTERED_BYTES_MISMATCH'):
                _calendar(Path(d),p.name,'0'*64)
