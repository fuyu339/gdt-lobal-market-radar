"""Unit-only mock owner handoff; no registered source or real market data."""
import tempfile,json
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
import unittest
from src.research_simplified import hybrid_private_detail_sidecar as side
from src.collectors import hybrid_twelve_owner as owner

def fixture():
    # Unit metadata only; no actual prices, no real report or owner receipt.
    rows=[{'candidate_id':'UNIT_DETAIL','score_lower':50.0,'display_eligible':False,'layout_geometry_bounds':None,'risk':['UNKNOWN']}]
    hand={'lane':'PRIVATE_CURRENT_PRODUCT','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
          'source_frame_sha256':'a'*64,'candidate_details_sha256':owner._digest(rows),'candidates':rows}
    result={'lane':'PRIVATE_CURRENT_PRODUCT','candidate_details':hand,'raw_price_rows_returned':False,
       'roster_asset_id':'G20','period':'D1','current_market_label':'UNIT','actual_capture_at':'UNIT'}
    scope={'candidates':rows,'strategy_status':{'PA':'COMPUTED'},'scope_reason':'UNIT_ONLY'}
    return result,scope

class TestSidecar(unittest.TestCase):
    def test_private_sidecar_exact_below_threshold_and_single_owner_read(self):
        result,scope=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            with patch.dict(owner._RUNTIME_FACTORIES,{'unit':object()}), \
                 patch('src.research_simplified.hybrid_owner_scan.run_registered_current',return_value=result) as reader, \
                 patch.object(side.report,'_scope_from_owner',return_value=scope),\
                 patch.object(side.report,'build',return_value={'unit':True}),\
                 patch.object(side.report,'write',return_value={'status':'COMPLETE_PRIVATE_REPORT_WRITE','unit_original':1}) as writer:
                out=side.write_registered_scope_with_details('unit','G20','D1',root/'report',root/'details')
            reader.assert_called_once_with('unit','G20','D1',return_private_details=True)
            writer.assert_called_once()
            self.assertEqual(out['receipt'],{'status':'COMPLETE_PRIVATE_REPORT_WRITE','unit_original':1})
            d=root/'details';s=out['private_detail_sidecar']
            self.assertEqual(s['candidate_count'],1)
            self.assertEqual(d.stat().st_mode&0o777,0o700)
            raw=(d/'candidate-details.json').read_bytes()
            self.assertEqual((d/'candidate-details.json').stat().st_mode&0o777,0o600)
            self.assertEqual((d/'receipt.json').stat().st_mode&0o777,0o600)
            self.assertEqual(sha256(raw).hexdigest(),s['file_sha256']['candidate-details.json'])
            self.assertEqual(json.loads(raw)['candidate_details'],result['candidate_details'])
            with self.assertRaises(ValueError):side._write_handoff(result,scope,d)
    def test_synthetic_lane_and_overlapping_output_rejected(self):
        result,scope=fixture();result['lane']='SYNTHETIC_ONLY'
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            with self.assertRaisesRegex(ValueError,'OWNER_BINDING'):side._write_handoff(result,scope,root/'d')
            with self.assertRaises(ValueError):side._distinct(root/'same',root/'same')
if __name__=='__main__':unittest.main()
