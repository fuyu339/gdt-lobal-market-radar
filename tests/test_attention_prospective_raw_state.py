from contextlib import contextmanager
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from src.production.integration import current_attention_producer as p
from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence

class TestAttentionProspectiveRawState(TestCase):
    def test_reconciled_source_may_observe_before_complete_role_score_without_grant(self):
        # Routing-only fixture. The actual source and raw role verification
        # are separate tested functions; these mocks grant no actual authority.
        clock=object.__new__(V2SnapshotClockEvidence)
        for k,v in {'registry':None,'registry_scope':'fixture','universe':SimpleNamespace(root=SimpleNamespace(snapshot_id='fixture',registry_known_at='fixture'))}.items():object.__setattr__(clock,k,v)
        inp=SimpleNamespace(clock=clock,source=SimpleNamespace(instrument_id='G18'),native_calendar=None)
        @contextmanager
        def load(*args,**kwargs):yield (inp,),{}
        status={'coverage':'UNKNOWN','per_asset':[{'instrument_id':'G18','actual_current_source_reconciled':True,'actual_source_verified':False}],'global_attention':[],'etf_attention':[]}
        with patch.object(p,'load_current_attention_inputs',load),patch.object(p,'compute_actual_attention_boards',return_value=status),patch('src.production.structure.formal_raw_role_state.observe_actual_raw_roles',return_value={'status':'OBSERVED_PARTIAL_RAW_ROLES','formal_role_ready':False}) as observer:
            r=p.produce_private_current_attention('/fixture',assets=('G18',),analysis_at=None,state_db='/private/state.sqlite')
        observer.assert_called_once();self.assertEqual(r['coverage'],'UNKNOWN');self.assertFalse(r['actual_A_board_complete']);self.assertFalse(r['raw_role_observations'][0]['formal_role_ready'])
        status['per_asset'][0]['actual_current_source_reconciled']=False
        with patch.object(p,'load_current_attention_inputs',load),patch.object(p,'compute_actual_attention_boards',return_value=status),patch('src.production.structure.formal_raw_role_state.observe_actual_raw_roles') as observer:
            r=p.produce_private_current_attention('/fixture',assets=('G18',),analysis_at=None,state_db='/private/state.sqlite')
        observer.assert_not_called();self.assertEqual(r['raw_role_observations'],[])
