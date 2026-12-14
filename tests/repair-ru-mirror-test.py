#!/usr/bin/env python3
"""Synthetic safety and byte-exact tests for private mirror repair."""
import base64
import errno
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('repair_ru_mirror', ROOT / 'scripts/repair-ru-mirror.py')
repair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repair)
gen_spec = importlib.util.spec_from_file_location('campaign_generator', ROOT / 'scripts/gen-campaign-strings.py')
generator = importlib.util.module_from_spec(gen_spec)
gen_spec.loader.exec_module(generator)


class RepairTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root / 'original'
        (self.source / 'ui').mkdir(parents=True)
        (self.source / 'b64.index.txt').write_text('ui/existing.txt\n')
        (self.source / 'ui/empty.fdf').write_bytes(b'')
        (self.source / 'ui/preserved.txt').write_bytes(b'original data')
        (self.source / 'ui/existing.txt').write_bytes(b'unchanged')
        self.archive = self.root / 'russian.zip'
        self.out = self.root / 'repaired'

    def tearDown(self):
        self.tmp.cleanup()

    def make_zip(self, items):
        with zipfile.ZipFile(self.archive, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            for name, data in items:
                z.writestr(name, data)

    def test_preserves_input_restores_only_missing_and_writes_b64(self):
        source_empty_stat = (self.source / 'ui/empty.fdf').stat()
        self.make_zip([('ui/empty.fdf', 'Русский текст'.encode()),
                       ('units/new.txt', b'ascii content'),
                       ('ui/preserved.txt', b'do not overwrite')])
        repaired, skipped = repair.run(self.source, self.archive, self.out)
        self.assertEqual((repaired, skipped), (2, 1))
        self.assertEqual((self.out / 'ui/empty.fdf').read_text(), 'Русский текст')
        self.assertEqual(base64.b64decode((self.out / 'ui/empty.fdf.b64').read_bytes()),
                         'Русский текст'.encode())
        self.assertEqual((self.out / 'b64.index.txt').read_text().splitlines(),
                         ['ui/empty.fdf', 'ui/existing.txt'])
        self.assertEqual((self.out / 'units/new.txt').read_bytes(), b'ascii content')
        self.assertEqual((self.out / 'ui/preserved.txt').read_bytes(), b'original data')
        self.assertEqual((self.source / 'ui/empty.fdf').read_bytes(), b'')
        self.assertEqual((self.source / 'ui/empty.fdf').stat().st_ino, source_empty_stat.st_ino)
        self.assertEqual((self.source / 'b64.index.txt').read_text(), 'ui/existing.txt\n')
        self.assertNotEqual((self.out / 'ui/empty.fdf').stat().st_ino, source_empty_stat.st_ino)
        self.assertNotEqual((self.out / 'ui/preserved.txt').stat().st_ino,
                            (self.source / 'ui/preserved.txt').stat().st_ino)
        (self.out / 'ui/preserved.txt').write_bytes(b'edited copy')
        self.assertEqual((self.source / 'ui/preserved.txt').read_bytes(), b'original data')
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(ValueError):
            repair.run(self.source, self.archive, self.out)
        self.assertEqual((self.out / 'ui/preserved.txt').read_bytes(), b'edited copy')

    def test_hardlinks_require_explicit_opt_in(self):
        self.make_zip([('ui/new.txt', b'new')])
        repair.run(self.source, self.archive, self.out, hardlink=True)
        self.assertEqual((self.out / 'ui/preserved.txt').stat().st_ino,
                         (self.source / 'ui/preserved.txt').stat().st_ino)
        (self.out / 'ui/preserved.txt').write_bytes(b'linked edit')
        self.assertEqual((self.source / 'ui/preserved.txt').read_bytes(), b'linked edit')

    def test_rejects_unsafe_zip_before_creating_output(self):
        for entries in [[('../outside.txt', b'bad')], [('ui/one.txt', b'x'), ('UI/ONE.TXT', b'y')],
                        [('ui/binary.exe', b'bad')], [('ui/big.txt', b'x' * (repair.MAX_FILE_SIZE + 1))]]:
            with self.subTest(name=entries[0][0]):
                self.make_zip(entries)
                with self.assertRaises(ValueError):
                    repair.run(self.source, self.archive, self.out)
                self.assertFalse(self.out.exists())
                self.assertFalse((self.root.parent / 'outside.txt').exists())

    def test_rejects_source_links_installation_and_nested_output(self):
        self.make_zip([('ui/new.fdf', b'valid')])
        with self.assertRaises(ValueError):
            repair.run(self.source, self.archive, self.source / 'inside')
        game = self.root / 'game'
        (game / 'Data').mkdir(parents=True)
        (game / '.build.info').write_text('fake')
        with self.assertRaises(ValueError):
            repair.run(self.source, self.archive, game / 'output')
        (self.source / 'ui/link').symlink_to('/tmp')
        with self.assertRaises(ValueError):
            repair.run(self.source, self.archive, self.out)
        self.assertFalse(self.out.exists())

    def test_hardlink_falls_back_to_copy_across_filesystems(self):
        src = self.source / 'ui/preserved.txt'
        dst = self.root / 'copy.txt'
        with patch.object(repair.os, 'link', side_effect=OSError(errno.EXDEV, 'cross-device')):
            repair.link_or_copy(src, dst)
        self.assertEqual(dst.read_bytes(), src.read_bytes())
        self.assertNotEqual(dst.stat().st_ino, src.stat().st_ino)

    def test_generates_campaign_strings_and_utf8_sidecars(self):
        (self.source / 'ui/framedef').mkdir()
        (self.source / 'ui/campaigninfoclassic.txt').write_text(
            '[Index]\nCampaignList="Human"\n\n[Human]\n'
            'Header="CAMP_HEAD"\nName="CAMP_NAME"\n'
            'Mission1="CAMP_HEAD","CAMP_NAME","campaign/classic/roc/test.w3m"\n')
        self.make_zip([('ui/framedef/globalstrings.fdf',
                        '    CAMP_HEAD "Глава",\n    CAMP_NAME "Кампания",\n'.encode())])
        repair.run(self.source, self.archive, self.out)
        index = (self.out / 'b64.index.txt').read_text().splitlines()
        for name in ('campaignstrings.txt', 'campaignstrings_exp.txt'):
            path = self.out / 'ui' / name
            self.assertIn('Кампания', path.read_text())
            self.assertIn('ui/' + name, index)
            self.assertEqual(base64.b64decode(path.with_name(name + '.b64').read_bytes()), path.read_bytes())
            self.assertFalse((self.source / 'ui' / name).exists())
        self.assertFalse((self.source / 'ui/framedef/globalstrings.fdf').exists())

    def test_existing_campaign_file_is_not_replaced(self):
        (self.source / 'ui/framedef').mkdir()
        (self.source / 'ui/campaigninfoclassic.txt').write_text(
            '[Index]\nCampaignList="Human"\n[Human]\nName="CAMP_NAME"\n')
        (self.source / 'ui/campaignstrings.txt').write_text('keep existing')
        self.make_zip([('ui/framedef/globalstrings.fdf', '    CAMP_NAME "Тест",\n'.encode())])
        repair.run(self.source, self.archive, self.out)
        self.assertEqual((self.out / 'ui/campaignstrings.txt').read_text(), 'keep existing')
        self.assertEqual((self.source / 'ui/campaignstrings.txt').read_text(), 'keep existing')
        self.assertIn('Тест', (self.out / 'ui/campaignstrings_exp.txt').read_text())

    def test_standalone_generator_refuses_either_existing_output(self):
        info = self.root / 'campaigninfo.txt'
        strings = self.root / 'globalstrings.fdf'
        info.write_text('[Index]\nCampaignList="Human"\n[Human]\nName="CAMP_NAME"\n')
        strings.write_text('    CAMP_NAME "Synthetic",\n')
        for name, other in [('campaignstrings.txt', 'campaignstrings_exp.txt'),
                            ('campaignstrings_exp.txt', 'campaignstrings.txt')]:
            with self.subTest(existing=name):
                out = self.root / (name + '-directory')
                out.mkdir()
                (out / name).write_text('preserve me')
                with self.assertRaises(FileExistsError):
                    generator.generate(info, strings, out)
                self.assertEqual((out / name).read_text(), 'preserve me')
                self.assertFalse((out / other).exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
