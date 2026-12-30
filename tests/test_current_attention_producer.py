import json,os,tempfile,unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace as NS
import pandas as pd
from src.production.integration.current_attention_producer import (_packet,_trust,load_current_attention_inputs,
        PACKET_SCHEMA,TRUST_SCHEMA)

class AttentionPacketTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);os.chmod(self.root,0o700)
        self.now=pd.Timestamp('2026-01-01T01:00:00Z')
        self.doc={'schema':PACKET_SCHEMA,'lane':'ACTUAL_REVIEW_ONLY','universe':{},
                  'source_snapshot_id':'fixture','market_as_of':'2026-01-01T00:00:00Z','analysis_at':str(self.now),
                  'registry_scope':'fixture','review_file':'review-attention-G18.json','calendar_file':None}
        self.pin={'packet_sha256':None,'review_sha256':self.put('review-attention-G18.json',b'fixture review'),'calendar_sha256':None}
        self.write_packet()
    def tearDown(self):self.tmp.cleanup()
    def put(self,name,raw):
        p=self.root/name;p.write_bytes(raw);os.chmod(p,0o600);return sha256(raw).hexdigest()
    def write_packet(self):self.pin['packet_sha256']=self.put('attention-G18.json',json.dumps(self.doc).encode())
    def test_missing_owner_registration_and_frozen_scope(self):
        with load_current_attention_inputs(self.root,assets=('G18',),analysis_at=self.now) as (inp,bad):
            self.assertEqual(inp,());self.assertIn('G18',bad)
        with load_current_attention_inputs(self.root,assets=('G30',),analysis_at=self.now) as (inp,bad):
            self.assertEqual(inp,());self.assertEqual(bad['G30'],'ATTENTION_AUTHORIZED_SCOPE_INVALID_OR_FROZEN')
    def test_packet_exact_owner_pin_and_no_trade_fields(self):
        self.put('attention-trust.json',json.dumps({'schema':TRUST_SCHEMA,'assets':{'G18':self.pin}}).encode())
        self.assertEqual(_trust(self.root)['G18'],self.pin)
        # Only mock typed universe parser to avoid asserting actual role evidence.
        u=NS(root=NS(lane='ACTUAL_REVIEW_ONLY',instrument_id='G18',market_as_of=self.doc['market_as_of']))
        with patch('src.production.integration.current_attention_producer.tr.universe',return_value=u):
            x,_,review,cal=_packet(self.root,'G18',self.pin,self.now)
        self.assertEqual(set(x),{'schema','lane','universe','source_snapshot_id','market_as_of','analysis_at','registry_scope','review_file','calendar_file'})
        self.assertIsNone(cal);self.assertEqual(review,b'fixture review')
        self.put('attention-G18.json',b'{}')
        with self.assertRaisesRegex(ValueError,'ATTENTION_REGISTERED_BYTES_MISMATCH'):_packet(self.root,'G18',self.pin,self.now)
        self.write_packet();self.put('review-attention-G18.json',b'altered')
        with patch('src.production.integration.current_attention_producer.tr.universe',return_value=u):
            with self.assertRaisesRegex(ValueError,'ATTENTION_REGISTERED_BYTES_MISMATCH'):_packet(self.root,'G18',self.pin,self.now)
    def test_stale_synthetic_and_legacy_not_admitted(self):
        self.doc['analysis_at']=str(self.now-pd.Timedelta(minutes=1));self.write_packet()
        with self.assertRaisesRegex(ValueError,'ATTENTION_CURRENT_PACKET_CLOCK'):_packet(self.root,'G18',self.pin,self.now)
        self.doc['analysis_at']=str(self.now);self.doc['lane']='SYNTHETIC_ONLY';self.write_packet()
        with self.assertRaisesRegex(ValueError,'ATTENTION_CURRENT_PACKET_LANE'):_packet(self.root,'G18',self.pin,self.now)
        self.doc['schema']='GDT_PRIVATE_CURRENT_ATTENTION_LEGACY_REQUEST_V1';self.write_packet()
        with self.assertRaisesRegex(ValueError,'ATTENTION_LEGACY_PORTABLE_VERIFIED_CLOCK_NOT_IMPLEMENTED'):_packet(self.root,'G18',self.pin,self.now)
