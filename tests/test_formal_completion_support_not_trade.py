from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import datetime,timezone
from unittest import TestCase
from unittest.mock import patch
from src.research_simplified import hybrid_personal_formal_v2 as formal,hybrid_simple_backup as backup
from src.production.integration import formal_v2_transport as tr

class TestFormalCompletionSupportNotTrade(TestCase):
    def test_registered_support_does_not_count_as_trade_or_no_signal(self):
        with TemporaryDirectory() as t:
            d=backup.private(Path(t)/'private')
            backup.write(d/'trust.json',backup.canonical({'schema':tr.TRUST_SCHEMA,'requests':{'request-completion.json':{'packet_sha256':'1'*64,'reviews':{'completion':'2'*64}}}}))
            with patch.object(tr,'load_actual_evidence',side_effect=AssertionError('support packet is not a standalone request')):
                r=formal.evaluate(d,assets=('G18',),analysis_at=datetime.now(timezone.utc))
            self.assertEqual(r['request_count'],0);self.assertEqual(r['completion_support_files'],1);self.assertEqual(r['formal_net_RR'],'UNKNOWN');self.assertFalse(r['formal_A_board_complete'])
