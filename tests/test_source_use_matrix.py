import unittest
from src.production.data.entitlements import build_matrix,evaluate,load_matrix,PURPOSES
class TestSourceUse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matrix=load_matrix()
    def test_complete_and_reproducible(self):
        self.assertEqual(self.matrix,build_matrix())
        rows=self.matrix['rows'];self.assertEqual(len({r['instrument_id'] for r in rows}),69)
        self.assertEqual(len({(r['instrument_id'],r['source_id']) for r in rows}),len(rows))
        self.assertTrue(all(set(r['purposes'])==set(PURPOSES) for r in rows))
    def test_histdata_scope_not_laundered(self):
        key=('G04','histdata_ny17_bid_m1_diagnostic')
        self.assertTrue(evaluate(self.matrix,*key,PURPOSES[0],already_obtained_authorized=True,diagnostic=True)['allowed'])
        for p in PURPOSES[1:]:
            self.assertFalse(evaluate(self.matrix,*key,p,quality_passed=True,already_obtained_authorized=True)['allowed'])
        self.assertFalse(evaluate(self.matrix,*key,PURPOSES[0],diagnostic=True)['allowed'])
        self.assertFalse(evaluate(self.matrix,*key,PURPOSES[0],already_obtained_authorized=True,diagnostic=True,automatic_acquisition=True)['allowed'])
    def test_unknown_and_tradingview_no_name_fuzzy_match(self):
        for s in ('tradingview','histdata_imitation','bogus'):
            for p in PURPOSES:self.assertFalse(evaluate(self.matrix,'G04',s,p,quality_passed=True,already_obtained_authorized=True,diagnostic=True)['allowed'])
    def test_reference_no_ohlc_or_ranking(self):
        k=('G02','treasury_daily_reference')
        self.assertFalse(evaluate(self.matrix,*k,PURPOSES[1],quality_passed=True,attribution=True)['allowed'])
        r=evaluate(self.matrix,*k,PURPOSES[2],data_kind='REFERENCE_ONLY',attribution=True,automatic_acquisition=True)
        self.assertTrue(r['allowed']);self.assertFalse(r['formal_eligible'])
        self.assertFalse(evaluate(self.matrix,*k,PURPOSES[2],data_kind='REFERENCE_ONLY')['allowed'])
    def test_no_formal_default_and_no_public_raw(self):
        for r in self.matrix['rows']:
            for p in PURPOSES:
                out=evaluate(self.matrix,r['instrument_id'],r['source_id'],p,data_kind=r['data_kind'],already_obtained_authorized=True,diagnostic=True,quality_passed=True,attribution=True)
                self.assertFalse(out['formal_eligible'])
                self.assertFalse(evaluate(self.matrix,r['instrument_id'],r['source_id'],p,data_kind=r['data_kind'],already_obtained_authorized=True,diagnostic=True,quality_passed=True,attribution=True,raw_publication=True)['allowed'])
    def test_actual_daily_entrypoint_blocks_crypto_network(self):
        from types import SimpleNamespace
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        from src.production.data import pipeline
        with TemporaryDirectory() as d, patch.object(pipeline,'binance_probe',side_effect=AssertionError('blocked source invoked')) as crypto, patch.object(pipeline,'treasury_probe',return_value=({},[])) as reference:
            m=pipeline.run(SimpleNamespace(as_of=None,live=True,db=str(Path(d)/'test.sqlite'),manifest=str(Path(d)/'test.json')))
            self.assertEqual(crypto.call_count,0);self.assertEqual(reference.call_count,1)
            self.assertEqual(m['data_approved_rows'],0);self.assertTrue(all(not r['source_use_gate']['private_daily_ohlc']['formal_eligible'] for r in m['assets']))
    def test_actual_public_source_guard(self):
        from src.production.data.entitlements import verify_public_entitlements
        blocked={'asset_rows':[{'instrument_id':'G04','market':{'status':'COMPUTED','provenance':{'source_id':'histdata_ny17_bid_m1_diagnostic','quality_grade':'S','necessary_checks':[True]*5,'attribution_label':'HistData','attribution_url':'https://www.histdata.com'}},'reference':{'status':'UNKNOWN'}}]}
        with self.assertRaisesRegex(ValueError,'PUBLIC_SOURCE_USE_MATRIX_BLOCKED'):verify_public_entitlements(blocked,self.matrix)
        from src.production.publication import build_redacted_public_export
        from datetime import datetime,timezone
        self.assertTrue(verify_public_entitlements(build_redacted_public_export(as_of=datetime.now(timezone.utc)).payload,self.matrix))
    def test_actual_public_cli_requires_matrix(self):
        from unittest.mock import patch
        from src.production.publication.__main__ import cli
        with patch('src.production.publication.__main__.verify_release_bundle',return_value={'status':'MOCK'}) as gate:
            cli(['--bundle','SYNTHETIC_DO_NOT_READ'])
            self.assertEqual(gate.call_args.kwargs['source_matrix'],self.matrix)
