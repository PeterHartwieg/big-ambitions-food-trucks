"""The harness build cache: what is reused, what is rebuilt, and what an unusable entry does. No .NET SDK needed."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/tests'))
import dotnet_harness


class DotnetHarnessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='ft-harness-tests-')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'repo'
        (self.root / 'Core/bin').mkdir(parents=True)
        (self.root / 'Core/FoodTrucks.Core.csproj').write_text('<Project />')
        self.source = self.root / 'Core/Rule.cs'
        self.source.write_text('class Rule { }')
        self.cache = Path(folder.name) / 'cache'
        self.builds = []
        self.returncode = 0
        for patcher in (patch.dict(os.environ, {'FT_TEST_HARNESS_CACHE': str(self.cache), 'FoodTrucksTestFaults': 'true'}),
                        patch.object(dotnet_harness, 'ROOT', self.root),
                        patch.object(dotnet_harness, 'sdk_version', lambda: '10.0.1'),
                        patch.object(dotnet_harness.subprocess, 'run', self.fake_build)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.new_process()
        self.addCleanup(self.new_process)

    def new_process(self):
        dotnet_harness.cache_folder.cache_clear()
        dotnet_harness.core_build.cache_clear()

    def fake_build(self, command, env, **_):
        project = Path(command[2])
        output = Path(command[command.index('-o') + 1])
        self.assertNotIn('foodtruckstestfaults', {name.lower() for name in env})
        self.builds.append(project.name)
        (output / ('Harness.dll' if project.name == 'Harness.csproj' else 'FoodTrucks.Core.dll')).write_bytes(project.read_bytes())
        return subprocess.CompletedProcess(command, self.returncode, 'error CS0000', '')

    def build(self, text='class Program { }', **options):
        return dotnet_harness.build_harness({'Program.cs': text}, [self.source], **options)

    def test_same_inputs_build_once_across_processes_and_checkouts(self):
        first = self.build(core=True)
        self.new_process()
        self.assertEqual(self.build(core=True), first)
        moved = self.root.with_name('other-checkout')
        self.root.rename(moved)
        self.source = moved / 'Core/Rule.cs'
        self.new_process()
        with patch.object(dotnet_harness, 'ROOT', moved):
            self.assertEqual(self.build(core=True), first)
        self.assertEqual(self.builds, ['FoodTrucks.Core.csproj', 'Harness.csproj'])

    def test_every_input_is_part_of_the_key(self):
        outputs = {self.build(), self.build('class Program { int x; }'), self.build(newtonsoft=True), self.build(defines=['DEV']),
                   self.build(configuration='Release'), self.build(nullable=False)}
        self.source.write_text('class Rule { int x; }')
        outputs.add(self.build())
        with patch.object(dotnet_harness, 'sdk_version', lambda: '10.0.2'):
            outputs.add(self.build())
        self.assertEqual(len(outputs), 8)
        self.assertEqual(len(self.builds), 8)

    def test_core_change_rebuilds_core_and_the_harnesses_that_use_it(self):
        first = dotnet_harness.build_harness({'Program.cs': ''}, core=True)
        self.source.write_text('class Rule { int x; }')
        self.new_process()
        self.assertNotEqual(dotnet_harness.build_harness({'Program.cs': ''}, core=True), first)
        self.assertEqual(self.builds, ['FoodTrucks.Core.csproj', 'Harness.csproj'] * 2)

    def test_damaged_unfinished_and_expired_entries_are_rebuilt(self):
        def damage(entry): (entry / 'Harness.dll').write_bytes(b'')
        def remove_file(entry): (entry / 'Harness.dll').unlink()
        def unfinished(entry): (entry / dotnet_harness.MANIFEST).unlink()
        def truncated(entry): (entry / dotnet_harness.MANIFEST).write_text('{"Harness')
        def expired(entry): os.utime(entry / dotnet_harness.MANIFEST, (0, time.time() - dotnet_harness.MAX_AGE - 60))
        for change in (damage, remove_file, unfinished, truncated, expired):
            with self.subTest(change.__name__):
                old = self.build()
                change(old.parent)
                new = self.build()
                self.assertNotEqual(new, old)
                self.assertTrue(new.read_bytes())
                self.assertEqual(self.build(), new)

    def test_only_entries_past_the_grace_day_are_deleted(self):
        ages = {'ignored': dotnet_harness.MAX_AGE + 60, 'deleted': dotnet_harness.MAX_AGE + dotnet_harness.DAY + 60}
        entries = {}
        for name, age in ages.items():
            entries[name] = self.build(name).parent
            os.utime(entries[name] / dotnet_harness.MANIFEST, (0, time.time() - age))
        self.new_process()
        dotnet_harness.cache_folder()
        self.assertTrue(entries['ignored'].exists())
        self.assertFalse(entries['deleted'].exists())

    def test_cleanup_leaves_folders_it_did_not_create(self):
        for name in ('my-old-project', 'a' * 32, f'{"a" * 32}-{"b" * 32}-copy'):
            (self.cache / name).mkdir(parents=True)
            (self.cache / name / 'notes.txt').write_text('keep')
            os.utime(self.cache / name, (0, 0))
        dotnet_harness.cache_folder()
        self.assertEqual(len(list(self.cache.glob('*/notes.txt'))), 3)

    def test_failed_build_raises_and_leaves_no_entry(self):
        self.returncode = 1
        with self.assertRaisesRegex(AssertionError, 'error CS0000'):
            self.build()
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_concurrent_builds_each_get_a_complete_output(self):
        with ThreadPoolExecutor(8) as pool:
            outputs = list(pool.map(lambda _: self.build(), range(8)))
        for output in outputs:
            self.assertTrue(dotnet_harness.usable(output.parent))
        self.assertIn(self.build(), outputs)


if __name__ == '__main__':
    unittest.main()
