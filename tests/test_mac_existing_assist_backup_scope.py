"""The real Mac backup reference reader follows either approved plist mode."""
import plistlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from deploy.macos.verify_private_core_offline import scope_from_plist,DB

class TestExistingMacAssistScope(TestCase):
    def test_existing_assist_preserves_exact_offline_backup_state(self):
        with TemporaryDirectory() as d:
            root=Path(d); repo=root/'repo'; repo.mkdir();state=root/'state';state.mkdir();p=root/'agent.plist'
            args=['/private/venv/bin/python','-B','-m','src.research_simplified.hybrid_simple_mac_recovery','assist',
                '--state',str(state),'--credentials','/private/existing-credentials.json',
                '--expected-folder','PRIVATE_FOLDER_FIXTURE','--database',DB,'--extra-database','personal-quota.sqlite',
                '--extra-database','daily-runs.sqlite','--repo','fixture/repo','--workflow','fixture.yml','--gh','/private/bin/gh']
            def put(a):
                p.write_bytes(plistlib.dumps({'Label':'com.gdt.private-daily-backup','ProgramArguments':a,'WorkingDirectory':str(repo)}))
            put(args)
            self.assertEqual(scope_from_plist(p),(repo.resolve(),state.resolve()))
            # Neither unrelated launchd commands nor altered DB scopes qualify.
            bad=args.copy();bad[3]='fixture.unrelated';put(bad)
            with self.assertRaisesRegex(ValueError,'EXISTING_BACKUP_AGENT_REQUIRED'):scope_from_plist(p)
            bad=args.copy();bad[bad.index('personal-quota.sqlite')]='other.sqlite';put(bad)
            with self.assertRaisesRegex(ValueError,'EXISTING_ASSIST_BACKUP_SCOPE_INVALID'):scope_from_plist(p)
            normal=['/private/venv/bin/python','-B','-m','src.research_simplified.hybrid_simple_backup','pull','--state',str(state),'--credentials','/private/existing-credentials.json','--database',DB]
            put(normal);self.assertEqual(scope_from_plist(p),(repo.resolve(),state.resolve()))
