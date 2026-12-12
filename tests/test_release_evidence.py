from pathlib import Path
import hashlib
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from desktop_calendar.storage import release_evidence as evidence
from desktop_calendar.storage.upgrade_snapshot import release_identity
from desktop_calendar.storage.authority_state import LifecycleError
from test_calendar_runtime import EphemeralProtection


class EvidenceTests(unittest.TestCase):
    def test_same_exe_and_version_different_business_code(self):
        with TemporaryDirectory() as d:
            root = Path(d)/'DesktopCalendar'
            archive = Path(d)/'fixture.zip'
            with zipfile.ZipFile(archive, 'w') as package:
                for name in (*evidence.CORE, 'resources/app/main.js','resources/app/calendar/dist/assets/main.js',
                             'app-version.txt','resources/app.asar'):
                    path = root/name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b'0.15.0')
                    package.write(path,'DesktopCalendar/'+name)
            source = release_identity(root)
            with self.assertRaises(LifecycleError):
                evidence.verify_package(archive, source)
            with patch.object(evidence,'ZIP_SHA256',hashlib.sha256(archive.read_bytes()).hexdigest()):
                evidence.verify_package(archive, source, root)
                legacy = dict(source)
                legacy.pop('components')
                with self.assertRaises(LifecycleError):
                    evidence.verify_package(archive, legacy)
                for name in source['components']:
                    if name == evidence.CORE[0]:
                        continue
                    with self.subTest(name=name):
                        (root/name).write_bytes(b'other code')
                        changed = release_identity(root)
                        self.assertEqual(changed['sha256'], source['sha256'])
                        with self.assertRaises(LifecycleError):
                            evidence.verify_package(archive, changed)
                        with self.assertRaises(LifecycleError):
                            evidence.verify_package(archive, source, root)
                        (root/name).write_bytes(b'0.15.0')

    def test_local_proof_binds_manifest(self):
        vault = EphemeralProtection()
        doc = {'source': {'version':'0.15.0'}, 'profile':'first'}
        with self.assertRaises(LifecycleError):
            evidence.authenticate(doc, vault)
        doc['origin_dpapi'] = vault.encrypt(evidence.attest(doc)).hex()
        evidence.authenticate(doc, vault)
        with self.assertRaises(LifecycleError):
            evidence.authenticate(dict(doc,profile='other'), vault)
