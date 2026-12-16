import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import updater


class ReleaseAssetsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src, self.dst = (Path(tmp.name) / d for d in ('source', 'target'))
        for folder in (self.src, self.dst):
            (folder / updater._ASSETS).mkdir(parents=True)
            (folder / 'DesktopCalendar.exe').write_bytes(folder.name.encode())
        self.old = self.dst / updater._ASSETS / 'old.js'
        self.old.write_bytes(b'original')
        (self.src / updater._ASSETS / 'new.js').write_bytes(b'new')
        known = patch.dict(updater._RELEASED_ASSETS, {'old.js': hashlib.sha256(b'original').hexdigest()})
        known.start()
        self.addCleanup(known.stop)

    def install(self):
        updater.copy_payload(self.src, self.dst, 'DesktopCalendar.exe')

    def test_prune_and_repeat(self):
        self.install()
        self.install()
        self.assertFalse(self.old.exists())
        self.assertEqual((self.old.parent / 'new.js').read_bytes(), b'new')

    def test_unknown_or_changed_refused_before_overwrite(self):
        unknown = self.old.with_name('extra.css')
        unknown.write_bytes(b'original')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(unknown.read_bytes(), b'original')
        unknown.unlink()
        self.old.write_bytes(b'custom')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(self.old.read_bytes(), b'custom')
        self.assertEqual((self.dst / 'DesktopCalendar.exe').read_bytes(), b'target')

    def test_failed_copy_and_late_change(self):
        with patch('updater.shutil.copy2', side_effect=PermissionError), patch('updater.time.sleep'):
            with self.assertRaises(PermissionError):
                self.install()
        self.assertEqual(self.old.read_bytes(), b'original')
        copy = updater.shutil.copy2
        def changed(src, dst):
            self.old.write_bytes(b'changed')
            copy(src, dst)
        with patch('updater.shutil.copy2', side_effect=changed):
            with self.assertRaises(ValueError):
                self.install()
        self.assertEqual(self.old.read_bytes(), b'changed')

    def test_incoming_name_kept(self):
        (self.src / updater._ASSETS / self.old.name).write_bytes(b'replaced')
        self.install()
        self.assertEqual(self.old.read_bytes(), b'replaced')

    def test_busy_tool_prevents_any_copy(self):
        for root in (self.src, self.dst):
            (root/'dcal').mkdir()
            for name in ('dcal.exe','runtime.dll'):
                (root/'dcal'/name).write_bytes(root.name.encode())
        original = Path.open
        for name in ('dcal.exe','runtime.dll'):
            def guarded(path, *args, **kwargs):
                if path == self.dst/'dcal'/name:
                    raise PermissionError('busy')
                return original(path, *args, **kwargs)
            with patch.object(Path,'open',guarded), patch('updater.shutil.copy2') as copy:
                with self.assertRaisesRegex(RuntimeError, 'MCP'):
                    self.install()
                copy.assert_not_called()
            self.assertEqual((self.dst/'DesktopCalendar.exe').read_bytes(),b'target')
            self.assertTrue(self.old.exists())
        self.install()
        self.assertEqual((self.dst/'dcal/dcal.exe').read_bytes(),b'source')

    def test_v016_release_hashes(self):
        self.assertIn('chat-Dxabe6dv.js',updater._RELEASED_ASSETS)
        self.old.rename(self.old.with_name('chat-Dxabe6dv.js'))
        with self.assertRaises(ValueError):
            self.install()
