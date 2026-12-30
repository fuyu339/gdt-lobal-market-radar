from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timezone
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch
from src.research_simplified import hybrid_personal_formal_v2 as formal,hybrid_simple_backup as backup
from src.production.integration.current_attention_producer import produce_private_current_attention,TRUST_SCHEMA
from src.research_simplified.hybrid_phase_paired_report import _render_lines

class TestPrivateAttentionDailyEntry(TestCase):
    def test_attention_only_manifest_stages_without_trade_pins_and_rejects_bad_source(self):
        now=datetime.now(timezone.utc)
        with TemporaryDirectory() as t:
            root=Path(t);store=backup.LocalStore(root/'store');state=backup.private(root/'state');source=backup.private(root/'source')
            files={'source.sqlite':b'SYNTHETIC_NOT_SOURCE','registry.sqlite':b'SYNTHETIC_NOT_REGISTRY','attention-G18.json':b'{"schema":"SYNTHETIC_NOT_ACTUAL"}','freshness-G18.json':b'NO_REAL_CURRENT_FRESHNESS'}
            for n,b in files.items():backup.write(source/n,b)
            m={'schema':formal.SCHEMA,'files':{n:backup.files_for(source/n,store) for n in files}}
            store.put(formal.MANIFEST_NAME,backup.canonical(m))
            pins={'schema':TRUST_SCHEMA,'assets':{'G18':{'packet_sha256':sha256(files['attention-G18.json']).hexdigest(),'review_sha256':'1'*64,'calendar_sha256':None}}}
            store.put(formal.ATTENTION_TRUST_NAME,backup.canonical(pins))
            store.put(formal.CURRENT_TRUST_NAME,backup.canonical({'schema':'GDT_PRIVATE_CURRENT_INVENTORY_TRUST_V1','assets':{'G18':{'file':'freshness-G18.json','sha256':sha256(files['freshness-G18.json']).hexdigest()}}}))
            with formal.stage_store(state,store) as (status,folder):
                self.assertEqual(status,'FORMAL_V2_INPUT_MATERIALIZED_NOT_ADMITTED')
                self.assertTrue((folder/'attention-trust.json').is_file());self.assertFalse((folder/'trust.json').exists())
                with patch('src.production.integration.formal_v2_transport.load_actual_evidence',side_effect=AssertionError('trade packet must not be loaded')):
                    with patch('src.production.structure.formal_raw_role_state.observe_actual_raw_roles',side_effect=AssertionError('unproved raw role must not persist')):
                        r=produce_private_current_attention(folder,assets=('G18',),analysis_at=now,state_db=state/'daily-runs.sqlite')
                self.assertEqual(r['coverage'],'UNKNOWN');self.assertEqual(r['verified_asset_count'],0);self.assertFalse(r['actual_A_board_complete'])
                self.assertIn('G18',r['input_blockers']);self.assertEqual(r['raw_role_observations'],[]);self.assertFalse((state/'daily-runs.sqlite').exists())
            self.assertFalse(folder.exists())
    def test_private_report_independent_attention_unknown_B_remains(self):
        d={'lane':'PRIVATE_CURRENT_PRODUCT','generated_at_utc':'2026-12-30T00:00:00+00:00','boards':{'new':{'global':[{'symbol':'SYNTH','strategy':'G6','direction':'short','score_lower':60.6,'direction_conflict':False}],'etf':[]},'old':{'global':[],'etf':[]}},'pool_coverage':{'global':{'coverage':'PARTIAL','ranking_status':'PARTIAL_SCOPE_ONLY'},'etf':{'coverage':'NOT_RUN','ranking_status':'NOT_RUN'}},'pair_rows':[],'coverage':[],'safe_summary':{},'stage_score_definition':None,'independent_attention':{'coverage':'UNKNOWN','verified_asset_count':0,'requested_input_asset_count':1,'global_attention':[],'etf_attention':[]}}
        lines=[]
        for line in _render_lines(d):
            if '同候选实际评分' in line:break
            lines.append(line)
        doc=''.join(lines);self.assertIn('独立当前Attention关注机会',doc);self.assertIn('UNKNOWN',doc);self.assertIn('SYNTH',doc);self.assertIn('A榜（正式机会）：NOT_RUN',doc)
