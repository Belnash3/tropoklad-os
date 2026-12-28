import argparse
import contextlib
import errno
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tropo import movein as m


class Move(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.home = self.base / 'home'
        self.home.mkdir()
        self.root = self.base / 'win'
        self.user = self.root / 'Users/Вера'
        self.photos = self.user / 'Pictures'
        self.photos.mkdir(parents=True)
        (self.root / 'Windows').mkdir()
        self.dest = self.home / 'Из Windows/Вера/Картинки'
        self.pic = self.photos / 'Фото.jpg'
        self.pic.write_bytes(b'photo')
        self.target = self.dest / self.pic.name
        self.enterContext(patch.object(m, 'RESERVE', 0))
        self.sync = self.enterContext(patch.object(os, 'sync'))

    def scan(self):
        return list(m.scan(self.root, 'test'))

    def pictures(self):
        return next(s for s in self.scan() if s.title == 'Картинки')

    def test_job_collision(self):
        folder = self.base / 'tropo-window'
        folder.mkdir()
        job = folder / 'move-1'
        stop = folder / 'move-1.stop'
        for p in (job, stop):
            p.write_text('чужой')
        with (patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.base)), patch.object(os, 'geteuid', return_value=1000),
              patch.object(m, 'disks', return_value=[]), contextlib.redirect_stdout(io.StringIO()),
              self.assertRaises(SystemExit)):
            m.run(argparse.Namespace(mount=False, look=False, job='1', json=True, go=None))
        self.assertTrue(job.exists() and stop.exists())

    def test_no_global_sync(self):
        m.transfer([self.pictures()], self.home)
        self.sync.assert_not_called()

    def test_directory_sync_error(self):
        s = self.pictures()
        def sync(fd):
            if Path(f'/proc/self/fd/{fd}').is_dir():
                raise OSError(errno.EIO, 'Ошибка')
        with patch.object(os, 'fsync', sync):
            m.transfer([s], self.home)
        self.assertTrue(s.bad)

    def test_short_write(self):
        s = self.pictures()
        real = os.fdopen
        def short(fd, mode):
            file = real(fd, mode)
            if 'w' in mode or '+' in mode:
                write = file.write
                file.write = lambda data: write(data[:2])
            return file
        with patch.object(os, 'fdopen', short):
            m.transfer([s], self.home)
        self.assertFalse(self.target.exists())
        self.assertTrue(s.bad)

    def test_changed_during_copy(self):
        def change(n):
            self.pic.write_bytes(b'other')
            os.utime(self.pic, (1, 1))
        with self.assertRaises(OSError):
            m.save(self.home, self.target.relative_to(self.home), self.root,
                   self.pic.relative_to(self.root), 5, change)
        self.assertFalse(self.target.exists())

    def test_short_bookmarks(self):
        self.pic.write_bytes(b'{"roots":{"a":{"url":"https://a"}}}')
        s = self.pictures()
        s.files = [(self.pic.relative_to(self.root), 'Chrome', 100)]
        self.assertFalse(m.bookmarks(s, lambda: None))
        self.assertTrue(s.bad)

    def test_cloud_allocated_and_encrypted(self):
        for flags in (m.ENCRYPTED, m.CLOUD):
            with self.subTest(flags=flags), patch.object(
                    m, 'attributes', lambda p, flags=flags: flags if p.name == self.pic.name else 0):
                s = self.pictures()
                self.assertFalse(s.files)
                self.assertTrue(s.cloud or s.skipped or s.bad)

    def test_onedrive_on_disk(self):
        # У скачанного файла OneDrive есть отметка повторного разбора, но содержимое на месте.
        with patch.object(m, 'attributes', return_value=0x420):
            s = self.pictures()
            m.transfer([s], self.home)
        self.assertEqual(self.target.read_bytes(), b'photo')
        self.assertFalse(s.cloud or s.skipped or s.bad)

    def test_cloud_after_scan(self):
        s = self.pictures()
        with patch.object(m, 'attributes', lambda p: m.CLOUD if p.name == self.pic.name else 0):
            m.transfer([s], self.home)
        self.assertTrue(s.bad)
        self.assertFalse(self.target.exists())

    def test_case(self):
        (self.root / 'Windows').rename(self.root / 'WINDOWS')
        (self.root / 'Users').rename(self.root / 'users')
        self.assertTrue(m.windows(self.root))
        self.assertTrue(self.pictures().files)

    def test_case_appdata(self):
        folder = self.user / 'appdata/local/Google/Chrome/User Data/Default'
        folder.mkdir(parents=True)
        (folder / 'bookmarks').write_text('{}')
        self.assertTrue(any(s.browsers for s in self.scan()))

    def test_unreported(self):
        (self.root / 'Users/photo.jpg').touch()
        (self.root / 'Users/Default').mkdir()
        (self.photos / 'desktop.ini').touch()
        rows = self.scan()
        text = m.report_text(rows)
        self.assertIn('photo.jpg', text)
        for word in ('Default', 'desktop.ini'):
            self.assertNotIn(word, text)
        self.assertFalse(list(m.details(rows)))

    def test_report_newline(self):
        s = self.pictures()
        s.bad.append(Path('a\\b\nc'))
        self.assertIn(r'a\\b\nc', m.report_text([s]))

    def test_duplicate_equal_sources(self):
        other = self.user / 'Изображения'
        other.mkdir()
        (other / self.pic.name).write_bytes(b'photo')
        for _ in range(2):
            m.transfer([self.pictures()], self.home)
            self.assertEqual(len(list(self.dest.iterdir())), 2)

    def test_unknown_sleep(self):
        for sig in (b'HIBR', b'RSTR', b'hi', b'????'):
            with self.subTest(sig=sig), self.assertRaises(m.TropoError):
                (self.root / 'HIBERFIL.SYS').write_bytes(sig)
                m.windows(self.root)

    def test_ro_rechecked(self):
        row = dict(name='test', fstype='ntfs', mountpoints=[str(self.root)])
        with (patch.object(m, 'disks', return_value=[row]),
              patch.object(os, 'statvfs', return_value=SimpleNamespace(f_flag=os.ST_RDONLY)),
              patch.object(os, 'fstatvfs', return_value=SimpleNamespace(f_flag=0)), m.mounted([]) as roots):
            self.assertFalse(roots)

    def test_unavailable_attributes(self):
        row = dict(name='test', fstype='ntfs', mountpoints=[str(self.root)])
        with (patch.object(os, 'getxattr', side_effect=OSError(errno.ENOTSUP, 'нет')),
              patch.object(m, 'disks', return_value=[row]),
              patch.object(os, 'statvfs', return_value=SimpleNamespace(f_flag=os.ST_RDONLY)),
              patch.object(os, 'fstatvfs', return_value=SimpleNamespace(f_flag=os.ST_RDONLY)), m.mounted([]) as roots):
            self.assertFalse(roots)

    def test_pinned_root(self):
        row = dict(name='test', fstype='ntfs', mountpoints=[str(self.root)])
        ro = SimpleNamespace(f_flag=os.ST_RDONLY)
        with (patch.object(m, 'disks', return_value=[row]), patch.object(os, 'statvfs', return_value=ro),
              patch.object(os, 'fstatvfs', return_value=ro), patch.object(os, 'getxattr', return_value=bytes(4)),
              m.mounted([]) as roots):
            self.root.rename(self.base / 'old')
            self.root.mkdir()
            self.assertTrue(m.windows(roots['test']))
            self.assertTrue(any(s.files for s in m.scan(roots['test'], 'test')))

    def test_partial_exit(self):
        self.pic.chmod(0)
        with (patch.object(m, 'mounted', return_value=contextlib.nullcontext({'test': self.root})),
              patch.object(os, 'geteuid', return_value=1000),
              patch.object(m.pwd, 'getpwuid', return_value=SimpleNamespace(pw_dir=str(self.home))),
              contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit)):
            m.run(argparse.Namespace(mount=False, look=False, job=None, json=False, go=['все']))

    def test_changed_before_copy(self):
        s = self.pictures()
        self.pic.unlink()
        self.pic.write_bytes(b'other')
        os.utime(self.pic, (1, 1))
        m.transfer([s], self.home)
        self.assertTrue(s.bad)
        self.assertFalse(self.target.exists())

    def test_space_blocks(self):
        with (patch.object(m.shutil, 'disk_usage', return_value=SimpleNamespace(free=5000)),
              patch.object(os, 'statvfs', return_value=SimpleNamespace(f_frsize=8192)),
              patch.object(m, 'save') as save, self.assertRaises(m.TropoError)):
            m.transfer([self.pictures()], self.home)
        save.assert_not_called()

    def test_failed_comparison(self):
        s = self.pictures()
        self.dest.mkdir(parents=True)
        self.target.write_bytes(b'photo')
        with patch.object(m, 'content', side_effect=FileNotFoundError), self.assertRaises(FileNotFoundError):
            m.available(self.home, self.target.relative_to(self.home), self.root, s.files[0][0], 5, lambda: None)

    def test_wrong_bytes(self):
        s = self.pictures()
        real = os.fdopen
        def corrupt(fd, mode):
            file = real(fd, mode)
            if 'w' in mode or '+' in mode:
                write = file.write
                file.write = lambda data: write(b'x' * len(data))
            return file
        with patch.object(os, 'fdopen', corrupt):
            m.transfer([s], self.home)
        self.assertFalse(self.target.exists())
        self.assertTrue(s.bad)

    def test_dangling_stop(self):
        folder = self.base / 'tropo-window'
        folder.mkdir()
        stop = folder / 'move-1.stop'
        (folder / 'move-1').touch()
        stop.symlink_to(self.pic)
        os.utime(self.pic, (1, 1))
        before = self.pic.stat().st_mtime_ns
        import subprocess
        subprocess.run(['bash', str(Path(m.__file__).parents[1] / 'lib/window'), 'move-stop', '1'],
                       env=dict(os.environ, XDG_RUNTIME_DIR=str(self.base)))
        self.assertEqual(before, self.pic.stat().st_mtime_ns)

    def test_no_report_on_windows(self):
        row = dict(name='test', fstype='ntfs', mountpoints=[str(self.root)])
        with (patch.object(m, 'disks', return_value=[row]), patch.object(os, 'geteuid', return_value=1000),
              patch.object(m.pwd, 'getpwuid', return_value=SimpleNamespace(pw_dir=str(self.user))),
              contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit)):
            m.run(argparse.Namespace(mount=False, look=False, job=None, json=True, go=['все']))
        self.assertFalse((self.user / 'Из Windows').exists())

    def test_bad_attribute_on_file(self):
        row = dict(name='test', fstype='ntfs', mountpoints=[str(self.root)])
        ro = SimpleNamespace(f_flag=os.ST_RDONLY)
        def attr(path, *args, **kwargs):
            if isinstance(path, Path) and path.name == self.pic.name:
                raise OSError(errno.ENODATA, 'нет')
            return bytes(4)
        with (patch.object(m, 'disks', return_value=[row]), patch.object(os, 'statvfs', return_value=ro),
              patch.object(os, 'fstatvfs', return_value=ro), patch.object(os, 'getxattr', attr),
              m.mounted([]) as roots):
            s = next(s for s in m.scan(roots['test'], 'test') if s.title == 'Картинки')
            self.assertTrue(s.bad)
            self.assertFalse(s.files)

    def test_stop_parent_link(self):
        import subprocess
        (self.base / 'tropo-window').symlink_to(self.photos)
        (self.photos / 'move-1').touch()
        subprocess.run(['bash', str(Path(m.__file__).parents[1] / 'lib/window'), 'move-stop', '1'],
                       env=dict(os.environ, XDG_RUNTIME_DIR=str(self.base)))
        self.assertFalse((self.photos / 'move-1.stop').exists())

    def test_resume_low_space(self):
        m.transfer([self.pictures()], self.home)
        with patch.object(m, 'RESERVE', 10**20):
            m.transfer([self.pictures()], self.home)
        self.assertEqual(self.target.read_bytes(), b'photo')

    def test_case_and_symbols(self):
        for name in ['фото.jpg', 'a:*?<>|".jpg', 'д' * 125 + '.jpg']:
            (self.photos / name).write_bytes(os.fsencode(name))
        self.dest.mkdir(parents=True)
        self.target.write_bytes(b'other')
        for _ in range(2):
            s = self.pictures()
            m.transfer([s], self.home)
            self.assertFalse(s.bad)
            self.assertEqual(self.target.read_bytes(), b'other')
            self.assertEqual(sorted(p.read_bytes() for p in self.dest.iterdir()),
                             sorted([b'other'] + [p.read_bytes() for p in self.photos.iterdir()]))
        self.assertLessEqual(len(os.fsencode(m.fit('я' * 300 + '.jpg', 100))), 255)

    def test_long(self):
        deep = Path(*(['x'*230]*20))
        with m.directory(self.photos, deep, True) as folder:
            (folder / 'deep').write_bytes(b'ok')
        m.transfer([self.pictures()], self.home)
        with m.directory(self.dest, deep, destination=True) as folder:
            self.assertEqual((folder / 'deep').read_bytes(), b'ok')

    def test_links(self):
        (self.photos / 'loop').symlink_to(self.user)
        (self.photos / 'link').symlink_to(self.pic)
        s = self.pictures()
        self.assertEqual(len(s.skipped), 2)
        (self.home / 'Из Windows').symlink_to(self.root)
        m.transfer([s], self.home)
        self.assertTrue(s.bad)
        self.assertFalse((self.root / 'Вера').exists())

    def test_no_space(self):
        s = self.pictures()
        with patch.object(m, 'RESERVE', 10**20), self.assertRaises(m.TropoError):
            m.transfer([s], self.home)
        self.assertTrue(s.pending)
        self.assertFalse(self.target.exists())
        for code in (errno.ENOSPC, errno.EDQUOT):
            self.dest.mkdir(parents=True, exist_ok=True)
            with patch.object(os, 'fsync', side_effect=OSError(code, 'нет места')), self.assertRaises(m.TropoError):
                m.transfer([s], self.home)
            self.assertTrue(s.pending)
            self.assertFalse(self.target.exists())

    def test_unplug(self):
        for error in (OSError(errno.EIO, 'отключён'), KeyboardInterrupt()):
            def unplug(n, error=error):
                if n:
                    raise error
            with patch.object(m, 'CHUNK', 2), self.assertRaises(type(error)):
                m.save(self.home, self.target.relative_to(self.home), self.root,
                       self.pic.relative_to(self.root), 5, unplug)
            self.assertFalse(list(self.dest.iterdir()))
        m.transfer([self.pictures()], self.home)
        self.assertEqual(self.target.read_bytes(), b'photo')

    def test_ro_rw_bitlocker(self):
        rows = [dict(name=node, fstype=fs, mountpoints=[str(self.root)]) for node, fs in
                [('rw','ntfs'),('locked','BitLocker')]]
        issues = []
        with patch.object(m, 'disks', return_value=rows), m.mounted(issues) as roots:
            self.assertFalse(roots)
        self.assertIn('BitLocker', str(issues))
        self.assertIn('открыт для записи', str(issues))

    def test_mount_commands(self):
        row = dict(name='/dev/test', fstype='ntfs', mountpoints=[])
        folder = self.base / 'mount'
        folder.mkdir()
        with (patch.object(m, 'disks', return_value=[row]), patch.dict(os.environ, PKEXEC_UID='1000'),
              patch.object(os, 'geteuid', return_value=0), patch.object(m.signal, 'signal'),
              patch.object(m.tempfile, 'mkdtemp', return_value=str(folder)),
              patch.object(m, 'sh', return_value=SimpleNamespace(ok=True, out='/dev/loop7')) as sh,
              patch.object(sys, 'stdin', io.StringIO()), contextlib.redirect_stdout(io.StringIO())):
            m.mount_helper()
        calls = [c.args for c in sh.call_args_list]
        self.assertEqual([c[0] for c in calls], ['losetup', 'mount', 'umount', 'losetup'])
        self.assertIn('--read-only', calls[0])
        self.assertIn('ro', calls[1][5].split(','))
        self.assertIn('/dev/loop7', calls[1])

    def test_job_parent_link(self):
        (self.base / 'tropo-window').symlink_to(self.photos)
        stop = self.photos / 'move-1.stop'
        stop.write_bytes(b'photo')
        with (patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.base)), patch.object(os, 'geteuid', return_value=1000),
              patch.object(m, 'disks', return_value=[]), contextlib.redirect_stdout(io.StringIO()),
              contextlib.suppress(SystemExit)):
            m.run(argparse.Namespace(mount=False, look=False, job='1', json=True, go=None))
        self.assertTrue(stop.exists())

    def test_report_preserved(self):
        s = self.pictures()
        s.bad.append(self.pic)
        p = self.home / m.report([s], self.home)
        before = p.read_bytes()
        s.bad.append(self.user)
        q = m.report([s], self.home)
        self.assertEqual(m.report([s], self.home), q)
        self.assertNotEqual(p, self.home / q)
        self.assertEqual(before, p.read_bytes())

    def test_end_to_end(self):
        folder = self.base / 'tropo-window'
        folder.mkdir()
        before = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in self.root.rglob('*')}
        for _ in range(2):
            with (patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.base)), patch.object(os, 'geteuid', return_value=1000),
                  patch.object(m, 'mounted', return_value=contextlib.nullcontext({'test': self.root})),
                  patch.object(m.pwd, 'getpwuid', return_value=SimpleNamespace(pw_dir=str(self.home))),
                  contextlib.redirect_stdout(io.StringIO()) as out):
                m.run(argparse.Namespace(mount=False, look=False, job='1', json=True, go=['все']))
            self.assertFalse(json.loads(out.getvalue())['warning'])
            self.assertEqual(list(folder.iterdir()), [])
            self.assertEqual(self.target.read_bytes(), b'photo')
            self.assertEqual(list(self.dest.iterdir()), [self.target])
            self.assertEqual(before, {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in self.root.rglob('*')})

    def test_existing_stop(self):
        folder = self.base / 'tropo-window'
        folder.mkdir()
        stop = folder / 'move-1.stop'
        stop.write_bytes(b'photo')
        with (patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.base)), patch.object(os, 'geteuid', return_value=1000),
              patch.object(m, 'disks', return_value=[]), contextlib.redirect_stdout(io.StringIO()),
              contextlib.suppress(SystemExit)):
            m.run(argparse.Namespace(mount=False, look=False, job='1', json=True, go=None))
        self.assertTrue(stop.exists())

    def test_no_more_space_after_scan(self):
        s = self.pictures()
        with (patch.object(m, 'RESERVE', 10), patch.object(m.shutil, 'disk_usage', side_effect=[
                SimpleNamespace(free=10**9), SimpleNamespace(free=0)]), self.assertRaises(m.TropoError)):
            m.transfer([s], self.home)
        self.assertTrue(s.pending)
        self.assertFalse(self.target.exists())

    def test_native_attributes(self):
        with patch.object(sys, 'byteorder', 'big'), patch.object(os, 'getxattr', return_value=m.CLOUD.to_bytes(4, 'big')):
            self.assertEqual(m.attributes(self.pic), m.CLOUD)

    def test_disconnect_read(self):
        real = m.readable
        def disconnected(path):
            f = real(path)
            read = f.read
            def unreliable(n):
                if f.tell():
                    raise OSError(errno.EIO, 'диск отключён')
                return read(n)
            f.read = unreliable
            return f
        s = self.pictures()
        with patch.object(m, 'readable', disconnected), patch.object(m, 'CHUNK', 2):
            m.transfer([s], self.home)
        self.assertTrue(s.bad)
        self.assertFalse(self.target.exists())

    def test_rejected_name(self):
        s = self.pictures()
        with patch.object(os, 'link', side_effect=OSError(errno.EINVAL, 'имя')):
            m.transfer([s], self.home)
        self.assertTrue(s.bad)
        self.assertFalse(self.target.exists())

    def test_window_stop(self):
        import subprocess
        folder = self.base / 'tropo-window'
        folder.mkdir()
        def stop(root):
            subprocess.run(['bash', str(Path(m.__file__).parents[1] / 'lib/window'), 'move-stop', '1'],
                           env=dict(os.environ, XDG_RUNTIME_DIR=str(self.base)), check=True)
            return True
        with (patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.base)), patch.object(os, 'geteuid', return_value=1000),
              patch.object(m, 'mounted', return_value=contextlib.nullcontext({'test': self.root})),
              patch.object(m, 'windows', stop), contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit)):
            m.run(argparse.Namespace(mount=False, look=False, job='1', json=True, go=None))
        self.assertIn('остановлен', json.loads(out.getvalue())['text'])
        self.assertEqual(list(folder.iterdir()), [])

    def test_source_overlap(self):
        with self.assertRaises(m.TropoError):
            m.transfer([self.pictures()], self.user)
        self.assertFalse((self.user / 'Из Windows').exists())

    def test_report_overlap(self):
        s = self.pictures()
        s.bad.append(self.pic)
        with self.assertRaises(m.TropoError):
            m.report([s], self.root)
        self.assertFalse((self.root / 'Из Windows').exists())

    def test_duplicate_users_dirs(self):
        (self.root / 'users').mkdir()
        with self.assertRaises((OSError, m.TropoError)):
            m.windows(self.root)

    def test_stop_hardlink(self):
        import subprocess
        folder = self.base / 'tropo-window'
        folder.mkdir()
        os.link(self.pic, folder / 'move-1')
        before = self.pic.stat()
        subprocess.run(['bash', str(Path(m.__file__).parents[1] / 'lib/window'), 'move-stop', '1'],
                       env=dict(os.environ, XDG_RUNTIME_DIR=str(self.base)))
        self.assertEqual(before.st_nlink, self.pic.stat().st_nlink)

    def test_unreadable_destination(self):
        self.dest.mkdir(parents=True)
        self.target.write_bytes(b'other')
        self.target.chmod(0)
        s = self.pictures()
        m.transfer([s], self.home)
        self.assertFalse(s.bad)
        self.target.chmod(0o600)
        self.assertEqual(self.target.read_bytes(), b'other')
        self.assertEqual((self.dest / 'Фото (2).jpg').read_bytes(), b'photo')

    def test_appdata_file(self):
        (self.user / 'AppData').write_bytes(b'photo')
        self.assertTrue(any(p.name == 'AppData' for s in self.scan() for p, _, _ in s.files))

    def test_missing_bookmark_roots(self):
        self.pic.write_text('{"roots":{"a":false}}')
        s = self.pictures()
        m.bookmarks(s, lambda: None)
        self.assertTrue(s.bad)

    def test_existing_short_copy(self):
        self.dest.mkdir(parents=True)
        self.target.write_bytes(b'ph')
        for _ in range(2):
            m.transfer([self.pictures()], self.home)
            self.assertEqual(self.target.read_bytes(), b'ph')
            self.assertEqual((self.dest / 'Фото (2).jpg').read_bytes(), b'photo')
            self.assertEqual(len(list(self.dest.iterdir())), 2)

    def test_race_at_publish(self):
        self.dest.mkdir(parents=True)
        link = os.link
        def competitor(*args, **kwargs):
            self.target.write_bytes(b'other')
            link(*args, **kwargs)
        s = self.pictures()
        with patch.object(os, 'link', competitor):
            m.transfer([s], self.home)
        self.assertTrue(s.bad)
        self.assertEqual(self.target.read_bytes(), b'other')

    def test_read_only_full(self):
        row = dict(name='test', fstype='ntfs', mountpoints=[str(self.root)])
        ro = SimpleNamespace(f_flag=os.ST_RDONLY)
        with (patch.object(m, 'disks', return_value=[row]), patch.object(os, 'statvfs', return_value=ro),
              patch.object(os, 'fstatvfs', return_value=ro), patch.object(os, 'getxattr', return_value=bytes(4)),
              m.mounted([]) as roots):
            sections = list(m.scan(roots['test'], 'test'))
            with patch.object(os, 'statvfs', return_value=SimpleNamespace(f_frsize=4096)), patch.object(
                    m.shutil, 'disk_usage', return_value=SimpleNamespace(free=10**9)):
                m.transfer(sections, self.home)
        self.assertEqual(self.target.read_bytes(), b'photo')
