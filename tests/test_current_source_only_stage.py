from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from src.research_simplified import hybrid_personal_formal_v2 as formal,hybrid_simple_backup as backup
from src.production.integration import current_inventory_producer as producer
from src.production.integration.current_source_report_freshness import verify_registered_current_source_coverage

class CurrentOnlyStage(TestCase):
    def test_private_current_source_only_transport_is_not_actual_admission(self):
        now=datetime.now(timezone.utc)
        with TemporaryDirectory() as d:
            root=Path(d);state=backup.private(root/'state');source=backup.private(root/'fixture')
            files={'source.sqlite':b'NOT_A_SOURCE_FIXTURE','freshness-G18.json':b'NOT_A_CURRENT_REVIEW_FIXTURE'}
            for name,raw in files.items():backup.write(source/name,raw)
            for registered in (False,True):
                store=backup.LocalStore(root/('yes' if registered else 'no'))
                store.put(formal.MANIFEST_NAME,backup.canonical({'schema':formal.SCHEMA,
                    'files':{k:backup.files_for(source/k,store) for k in files}}))
                if registered:store.put(formal.CURRENT_TRUST_NAME,backup.canonical({'schema':producer.SCHEMA,
                    'assets':{'G18':{'file':'freshness-G18.json','sha256':sha256(files['freshness-G18.json']).hexdigest()}}}))
                with formal.stage_store(state,store) as (status,folder):
                    if not registered:
                        self.assertIsNone(folder);continue
                    self.assertEqual(status,'FORMAL_V2_INPUT_MATERIALIZED_NOT_ADMITTED')
                    self.assertFalse((folder/'trust.json').exists());self.assertFalse((folder/'registry.sqlite').exists())
                    self.assertFalse(verify_registered_current_source_coverage(folder,assets=('G18',),analysis_at=now)['actual_latest_market_verified'])
                    result=producer.produce_actual_current_inventory(folder,assets=('G18',),analysis_at=now)
                    self.assertEqual(result.evaluations,());self.assertEqual(result.producer_blockers,(('G18','FORMAL_A_CURRENT_REQUEST_GROUP_EMPTY'),))
                    self.assertEqual(formal.evaluate(folder,assets=('G18',),analysis_at=now)['formal_net_RR'],'UNKNOWN')
                if registered:self.assertFalse(folder.exists())

    def test_current_genesis_without_trade_registry_reaches_fixed_verifier_only(self):
        now=datetime.now(timezone.utc)
        with TemporaryDirectory() as d:
            root=backup.private(Path(d)/'current')
            fresh={'file':'freshness-G15.json','sha256':'a'*64,
                'genesis':{'file':'review-genesis-G15.json','sha256':'b'*64,'logical_snapshot_id':'reviewed-id','registry_scope':'reviewed-scope'}}
            backup.write(root/producer.TRUST,backup.canonical({'schema':producer.SCHEMA,'assets':{'G15':fresh}}))
            with patch('src.production.integration.current_genesis_input_loader.prepare_actual_genesis_scope',return_value=None) as verify:
                r=producer.produce_actual_current_inventory(root,assets=('G15',),analysis_at=now)
            verify.assert_called_once()
            self.assertEqual(verify.call_args.args[3],{})
            self.assertEqual(r.evaluations,())
