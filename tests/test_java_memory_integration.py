"""The heap policy is shared across presets and Java stages without affecting science."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'gui'))
import java_memory
import parameters
import resume_state
import run_records
import runner


class JavaMemoryIntegration(unittest.TestCase):
    def test_local_preference_survives_restart_without_erasing_fiji_or_other_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.local.json'
            original = {'fiji_dir': 'existing-fiji', 'python_executable': 'existing-python',
                        'unrelated': {'preserve': True}}
            runner.save_json(path, original)
            with patch.object(runner, 'settings_path', return_value=path):
                runner.save_java_memory_percent('60')
                saved = json.loads(path.read_text(encoding='utf-8'))
                self.assertEqual(saved, {**original, 'java_memory_percent': 60})
                reopened = runner.load_profile('raw', 'ThunderSTORM', 'meanshift')
                self.assertEqual(reopened.config['java_memory_percent'], 60)
                with self.assertRaises(ValueError):
                    runner.save_java_memory_percent(100)
                self.assertEqual(json.loads(path.read_text(encoding='utf-8')), saved)

    def test_legacy_preset_without_memory_uses_default_not_current_machine_preference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = root / 'settings.local.json'
            runner.save_json(settings, {'java_memory_percent': 75})
            with patch.object(runner, 'settings_path', return_value=settings):
                profile = runner.load_profile('raw', 'ThunderSTORM', 'meanshift')
                self.assertEqual(profile.config['java_memory_percent'], 75)
                portable = parameters.export_preset(profile, ('localize',), 100, 8, 10)
                portable.pop('java_memory_percent', None)
                path = root / 'legacy-preset.json'
                runner.save_json(path, portable)
                imported, selected = parameters.import_preset(path, 'Picasso')
            self.assertEqual(selected, ('localize',))
            self.assertEqual(imported.config['java_memory_percent'], 50)

    def test_shared_preset_round_trip_resolves_each_engine_and_records_actual_heap(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'input.csv'
            source.write_text('frame,x [nm],y [nm]\n1,10,20\n', encoding='utf-8')
            profile = runner.load_profile('cached', 'ThunderSTORM', 'meanshift')
            profile.config['java_memory_percent'] = 60
            preset = root / 'preset.json'
            runner.save_json(preset, parameters.export_preset(profile, ('morphology',), 100, 8, 10))
            imported, selected = parameters.import_preset(preset, 'Picasso')
            self.assertEqual(imported.config['java_memory_percent'], 60)
            with patch.object(java_memory, 'physical_memory_bytes', return_value=16 * 1024 ** 3):
                for engine in runner.ENGINES:
                    with self.subTest(engine=engine):
                        folder = root / engine.replace(' ', '-')
                        folder.mkdir()
                        job = runner.make_job(imported, engine, str(source), False, selected,
                                              str(root), 100, 8, None, 10)
                        config = runner.file_config(job, source, folder)
                        self.assertEqual(config['java_memory_resolved']['max_heap_mib'], 9830)
                        run_records.save_parameters(folder, config)
                        record = json.loads((folder / 'parameters.json').read_text(encoding='utf-8'))
                        self.assertEqual(record['java_memory_percent'], 60)
                        self.assertEqual(record['java_memory_resolved']['jvm_option'], '-Xmx9830m')
                        readable = (folder / 'parameters.md').read_text(encoding='utf-8')
                        self.assertIn('Resolved Java heap', readable)
                        self.assertIn('-Xmx9830m', readable)
                        portable = json.loads((folder / 'parameters-preset.json').read_text(encoding='utf-8'))
                        self.assertEqual(portable['java_memory_percent'], 60)
                        self.assertNotIn('java_memory_resolved', portable)

    def test_changing_only_heap_budget_keeps_completed_results_reusable(self):
        profile = runner.load_profile('raw', 'ThunderSTORM', 'meanshift')
        config = runner.configured_profile(profile, ('localize',), 100, 8, None, 10)
        for engine in runner.ENGINES:
            with self.subTest(engine=engine):
                before = resume_state.scientific_signature(config, engine, ('localize',))
                changed = deepcopy(config)
                changed['java_memory_percent'] = 75
                changed['java_memory_resolved'] = java_memory.resolve(75, 64 * 1024 ** 3)
                self.assertEqual(before, resume_state.scientific_signature(changed, engine, ('localize',)))
                changed['input']['pixel_size_nm'] = 101
                self.assertNotEqual(before, resume_state.scientific_signature(changed, engine, ('localize',)))

    def test_java_child_policy_applies_to_localization_and_morphology_with_matlab_isolated(self):
        inherited = {'JAVA_TOOL_OPTIONS': '-Xmx1g -Dkeep="hello world"',
                     '_JAVA_OPTIONS': '-Xms512m -Dother=yes', 'MORSTORM_TEST_VALUE': 'preserve'}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(java_memory, 'physical_memory_bytes', return_value=16 * 1024 ** 3):
                for engine in runner.ENGINES:
                    for mode, backend, modules in (
                            ('raw', 'ThunderSTORM', ('localize',)),
                            ('cached', 'Picasso', ('morphology',))):
                        with self.subTest(engine=engine, modules=modules):
                            profile = runner.load_profile(mode, backend, 'meanshift')
                            profile.config['java_memory_percent'] = 50
                            source = root / ('input.tif' if mode == 'raw' else 'input.hdf5')
                            job = runner.make_job(profile, engine, str(source), False, modules,
                                                  str(root), 100, 8, None, 10)
                            with patch.dict(os.environ, inherited, clear=True):
                                _, env = runner.command(job, job.output / 'run-config.json')
                                self.assertEqual(dict(os.environ), inherited)
                            if engine == 'A MATLAB':
                                self.assertEqual(env['JAVA_TOOL_OPTIONS'], inherited['JAVA_TOOL_OPTIONS'])
                                self.assertEqual(env['_JAVA_OPTIONS'], inherited['_JAVA_OPTIONS'])
                                self.assertEqual(env['MORSTORM_CHILD_JAVA_MEMORY'], '1')
                                self.assertEqual(env['MORSTORM_CHILD_JAVA_TOOL_OPTIONS'],
                                                 '-Dkeep="hello world" -Xmx8192m')
                            else:
                                self.assertEqual(env['JAVA_TOOL_OPTIONS'], '-Dkeep="hello world" -Xmx8192m')
                                self.assertEqual(env['_JAVA_OPTIONS'], '-Dother=yes')
                            self.assertEqual(env['MORSTORM_TEST_VALUE'], 'preserve')

    def test_drift_only_does_not_modify_java_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = runner.load_profile('cached', 'ThunderSTORM', 'meanshift')
            for engine in runner.ENGINES:
                with self.subTest(engine=engine):
                    job = runner.make_job(profile, engine, str(root / 'input.csv'), False, ('drift',),
                                          str(root), 100, 8, None, 10)
                    with patch.dict(os.environ, {'JAVA_TOOL_OPTIONS': '-Xmx1g'}, clear=True):
                        _, env = runner.command(job, job.output / 'run-config.json')
                    self.assertEqual(env['JAVA_TOOL_OPTIONS'], '-Xmx1g')
                    self.assertNotIn('MORSTORM_CHILD_JAVA_MEMORY', env)


if __name__ == '__main__':
    unittest.main()
