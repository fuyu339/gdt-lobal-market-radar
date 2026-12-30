"""Actual reference transport negative scope, no mocked actual authority."""
import unittest,json,hashlib,os,sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
import pandas as pd
from src.production.structure.formal_obstacle_v2_materialization import (REFERENCE_SCHEMA,parse_completion_reference)
from src.production.integration import formal_v2_transport as tr
from src.production.integration.current_attention_producer import (load_current_attention_inputs,PACKET_SCHEMA,TRUST_SCHEMA)
from src.production.integration.current_inventory_producer import SCHEMA as FRESH_TRUST_SCHEMA
from src.production.structure.registry import ZoneRegistry

class CompletionReference(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name);os.chmod(self.root,0o700)
        self.now=pd.Timestamp('2026-01-01T02:00:00Z')
        self.ref={'schema':REFERENCE_SCHEMA,'completion_file':'request-role-completion.json','instrument_id':'G18',
                  'execution_timeframe':'D1','logical_snapshot_id':'logical','source_snapshot_id':'physical',
                  'market_as_of':'2026-01-01T00:00:00Z','decision_at':'2026-01-01T00:05:00Z',
                  'registry_known_at':'2026-01-01T00:10:00Z','registry_scope':'scope'}
        with ZoneRegistry(self.root/'registry.sqlite'):pass
        sqlite3.connect(self.root/'source.sqlite').close();os.chmod(self.root/'source.sqlite',0o600)
        self.review=self.put('review-attention-G18.json',b'not-independent-review')
        self.fresh=self.put('freshness-G18.json',b'not-fresh')
        self.put('current-inventory-trust.json',{'schema':FRESH_TRUST_SCHEMA,'assets':{'G18':{'file':'freshness-G18.json','sha256':self.fresh}}})
    def tearDown(self):self.temp.cleanup()
    def put(self,name,data):
        b=data if type(data)is bytes else json.dumps(data,sort_keys=True).encode()
        p=self.root/name;p.write_bytes(b);p.chmod(0o600);return hashlib.sha256(b).hexdigest()
    def attention(self,ref):
        p=self.put('attention-G18.json',{'schema':PACKET_SCHEMA,'lane':'ACTUAL_REVIEW_ONLY','universe':ref,
          'source_snapshot_id':'physical','market_as_of':self.ref['market_as_of'],'analysis_at':str(self.now),
          'registry_scope':'scope','review_file':'review-attention-G18.json','calendar_file':None})
        self.put('attention-trust.json',{'schema':TRUST_SCHEMA,'assets':{'G18':{'packet_sha256':p,'review_sha256':self.review,'calendar_sha256':None}}})
        with load_current_attention_inputs(self.root,assets=('G18',),analysis_at=self.now) as (inputs,bad):
            return inputs,bad
    def test_attention_reference_missing_completion_and_wrong_scope(self):
        got=parse_completion_reference(self.ref)
        self.assertEqual(got.logical_snapshot_id,'logical')
        self.assertEqual(got.source_snapshot_id,'physical')
        inputs,bad=self.attention(self.ref)
        self.assertEqual(inputs,());self.assertEqual(bad['G18'],'V2_COMPLETION_ACTUAL_REFERENCE_UNVERIFIED')
        inputs,bad=self.attention({**self.ref,'registry_scope':'wrong'})
        self.assertEqual(inputs,());self.assertEqual(bad['G18'],'ATTENTION_COMPLETION_REFERENCE_SCOPE')
        inputs,bad=self.attention({**self.ref,'instrument_id':'G30'})
        self.assertEqual(inputs,());self.assertEqual(bad['G18'],'ATTENTION_CURRENT_UNIVERSE_SCOPE')
    def test_actual_strategy_reference_never_turns_unregistered_materialization_into_clock(self):
        def prepare(ref):
            clock={'universe':ref,'review_file':'review-attention-G18.json','decision_at':self.ref['registry_known_at'],'source_snapshot_id':'physical'}
            p=self.put('request.json',{'schema':tr.PACKET_SCHEMA,'lane':'ACTUAL_REVIEW_ONLY','strategy':'PA',
               'universe':ref,'current_source_snapshot_id':'physical-current','market_as_of':self.ref['market_as_of'],
               'analysis_at':str(self.now),'registry_scope':'scope','clocks':{'prior':clock,'signal':clock}})
            self.put('trust.json',{'schema':tr.TRUST_SCHEMA,'requests':{'request.json':{'packet_sha256':p,'reviews':{'prior':self.review,'signal':self.review}}}})
        prepare(self.ref)
        with self.assertRaisesRegex(ValueError,'V2_COMPLETION_ACTUAL_REFERENCE_UNVERIFIED'):
            with tr.load_actual_evidence(self.root,analysis_at=self.now,assets={'G18'}):pass
        prepare({**self.ref,'source_snapshot_id':'different'})
        with self.assertRaisesRegex(ValueError,'V2_COMPLETION_REFERENCE_SCOPE_MISMATCH'):
            with tr.load_actual_evidence(self.root,analysis_at=self.now,assets={'G18'}):pass
    def test_reference_exact_shape_and_chronology(self):
        for bad in ({**self.ref,'price':1},{**self.ref,'completion_file':'../request-role.json'},
                    {**self.ref,'registry_known_at':'2050-01-01T00:00:00Z'},
                    {**self.ref,'decision_at':'2025-01-01T00:00:00Z'}):
            with self.assertRaises(ValueError):parse_completion_reference(bad)
        self.assertIsNone(parse_completion_reference({'root':{}}))
