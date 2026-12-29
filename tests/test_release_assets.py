import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import updater


class ReleaseAssetsTests(unittest.TestCase):
    def test_v0180_production_asset_manifest(self):
        # All 13 files in the published ZIP, including CSS reused by later builds.
        names = (
            'chat-B_4kep65.js', 'chat-CF4p_qd9.css', 'editor-D-xeZ7sW.js',
            'index-Cldaf_r7.css', 'index-H6UZTE4E.js', 'settings-DlOkEa03.css',
            'settings-ihkWV8ky.js', 'time-desktop-editor-BrCDzims.js',
            'time-desktop-editor-CgrT8bLw.css', 'time-desktop-grid-BexnlRk2.css',
            'time-desktop-grid-DSi3UlTf.js', 'workspace-BTl0Df-g.js', 'workspace-D5QiX_ye.css',
        )
        rows = ''.join(f'{name} {updater._RELEASED_ASSETS[name]}\n' for name in sorted(names))
        self.assertEqual(hashlib.sha256(rows.encode()).hexdigest(),
                         '69a0e8576214cdeef9918ae3f92ffc7bb951600cf7feebf45ac860dfda2abb32')

    def test_v0180_changed_asset_preserved_before_any_copy(self):
        changed = self.old.with_name('chat-B_4kep65.js')
        changed.write_bytes(b'changed after installation')
        with patch('updater.shutil.copy2') as copy:
            with self.assertRaisesRegex(ValueError, 'chat-B_4kep65'):
                self.install()
            copy.assert_not_called()
        self.assertEqual(changed.read_bytes(), b'changed after installation')
        self.assertEqual((self.dst / 'DesktopCalendar.exe').read_bytes(), b'target')

    def test_v0161_production_asset_manifest(self):
        # SHA-256 of sorted "filename digest\n" rows from the published ZIP.
        names = (
            'chat-Bu7_ag3b.js', 'chat-CF4p_qd9.css', 'editor-BGspT0WL.js',
            'index-BM9vQV1J.css', 'index-Cf5VpXzJ.js', 'settings-Er3F5XIs.css',
            'settings-dPFbXAfU.js', 'workspace-BFrk84GU.css', 'workspace-BPGi5zh4.js',
        )
        rows = ''.join(f'{name} {updater._RELEASED_ASSETS[name]}\n' for name in sorted(names))
        self.assertEqual(hashlib.sha256(rows.encode()).hexdigest(),
                         '9c8b7210cce68b01f9443d4c8cd5b43c69f68d385aea3f42d453a2baba1e9891')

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
