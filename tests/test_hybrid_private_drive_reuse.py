"""Only provider-confirmed immutable chunks can avoid duplicate downloads."""
import unittest
from unittest.mock import patch
from src.research_simplified import hybrid_simple_backup as b
class DriveReuse(unittest.TestCase):
    def test_existing_exact_provider_hash_and_size_avoids_refetch(self):
        s=b.DriveStore.__new__(b.DriveStore);raw=b'synthetic readonly fixture';k=b.sha(raw)
        for prefix in (b.PREFIX+'chunk-',b.PREFIX+'recovery-chunk-'):
            with patch.object(s,'_list',return_value=[{'sha256Checksum':k,'size':str(len(raw))}]) as ls,patch.object(s,'get') as get,patch.object(s,'_request') as remote:
                s.put(prefix+k,raw);ls.assert_called_once_with(prefix+k,True);get.assert_not_called();remote.assert_not_called()
    def test_missing_checksum_requires_full_readback_and_conflict_rejected(self):
        s=b.DriveStore.__new__(b.DriveStore);raw=b'synthetic readonly fixture';k=b.sha(raw);name=b.PREFIX+'chunk-'+k
        with patch.object(s,'_list',return_value=[{'size':str(len(raw))}]),patch.object(s,'get',return_value=raw) as get:s.put(name,raw);get.assert_called_once_with(name)
        for row in ({'sha256Checksum':'f'*64,'size':str(len(raw))},{'sha256Checksum':k,'size':str(len(raw)+1)}):
            with patch.object(s,'_list',return_value=[row]),patch.object(s,'get') as get,patch.object(s,'_request') as remote:
                with self.assertRaisesRegex(ValueError,'IMMUTABLE_CONFLICT'):s.put(name,raw)
                get.assert_not_called();remote.assert_not_called()
        # A named manifest/ordinary object is not covered by the chunk shortcut.
        with patch.object(s,'_list',return_value=[{'sha256Checksum':k,'size':str(len(raw))}]),patch.object(s,'get',return_value=raw) as get:s.put(b.PREFIX+'ordinary-fixture',raw);get.assert_called_once()
    def test_new_upload_requires_actual_readback(self):
        s=b.DriveStore.__new__(b.DriveStore);s.folder_id='SYNTHETIC_FOLDER_ONLY';raw=b'synthetic readonly fixture';name=b.PREFIX+'chunk-'+b.sha(raw)
        with patch.object(s,'_list',return_value=[]),patch.object(s,'_request',return_value=b'{}') as request,patch.object(s,'get',return_value=raw) as get:
            s.put(name,raw);self.assertEqual(request.call_args.args[0],'POST');get.assert_called_once_with(name)
        with patch.object(s,'_list',return_value=[]),patch.object(s,'_request',return_value=b'{}'),patch.object(s,'get',return_value=b'wrong'):
            with self.assertRaisesRegex(ValueError,'DRIVE_WRITE_READBACK'):s.put(name,raw)
