"""Optional empty cleanup groups must not require a native table backend."""
from copy import deepcopy
from dataclasses import replace
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'gui'))
import runner


STAGES=('pre_drift_postfit','postfit')


def make_job(root, backend='ThunderSTORM', engine='B Python'):
    config={
        'parameter_preset':backend,
        'local_b_provider_dir':str(root/'providers'),
        'morphology':{'fiji_dir':''},
        'drift':{'method':'meanshift','official':{
            'matlab_executable':str(root/'matlab-executable'),'root':str(root/'author-sources')}},
        'table_python':str(root/'table-python'),
        'pre_drift_postfit':{'formula':'   '},
        'postfit':{},
    }
    extension='.hdf5' if backend=='Picasso' else '.csv'
    return runner.Job(engine,root/('source'+extension),False,STAGES,config,root/'results'/'job')


class CleanupDependencies(unittest.TestCase):
    def test_noop_groups_require_neither_fiji_nor_picasso_in_python_engines(self):
        for backend in runner.BACKENDS:
            for engine in ('B Python','A Python'):
                with self.subTest(backend=backend,engine=engine),TemporaryDirectory() as directory:
                    job=make_job(Path(directory),backend,engine)
                    original=deepcopy(job.config)
                    with patch('importlib.util.find_spec',return_value=None) as find_spec:
                        runner.check_dependencies(job)
                    find_spec.assert_not_called()
                    self.assertEqual(job.config,original)

    def test_enabled_thunderstorm_operation_still_requires_fiji_with_blank_formula(self):
        operations=({'formula':'intensity>0'},{'duplicates':True},{'density':True},{'merge':True})
        for stage in STAGES:
            for settings in operations:
                with self.subTest(stage=stage,settings=settings),TemporaryDirectory() as directory:
                    job=make_job(Path(directory))
                    job.config[stage]={**job.config[stage],**settings}
                    with self.assertRaisesRegex(ValueError,'Fiji application folder'):
                        runner.check_dependencies(job)

    def test_picasso_zero_photon_bound_and_other_operations_still_require_picasso(self):
        operations=({'min_photons':0},{'max_precision_nm':20},{'link':True})
        for stage in STAGES:
            for settings in operations:
                with self.subTest(stage=stage,settings=settings),TemporaryDirectory() as directory:
                    job=make_job(Path(directory),'Picasso')
                    job.config[stage]=settings
                    with patch('importlib.util.find_spec',return_value=None) as find_spec:
                        with self.assertRaisesRegex(ImportError,'Picasso is missing'):
                            runner.check_dependencies(job)
                    find_spec.assert_called_once_with('picasso')

    def test_matlab_noop_still_requires_matlab_and_python_helper(self):
        for backend in runner.BACKENDS:
            with self.subTest(backend=backend),TemporaryDirectory() as directory:
                root=Path(directory)
                job=make_job(root,backend,'A MATLAB')
                with self.assertRaisesRegex(FileNotFoundError,'MATLAB executable'):
                    runner.check_dependencies(job)
                Path(job.config['drift']['official']['matlab_executable']).touch()
                with self.assertRaisesRegex(FileNotFoundError,'Python executable for localization tables'):
                    runner.check_dependencies(job)
                Path(job.config['table_python']).touch()
                with patch('importlib.util.find_spec',return_value=None) as find_spec:
                    runner.check_dependencies(job)
                find_spec.assert_not_called()

    def test_empty_groups_do_not_add_java_options_for_any_engine(self):
        for backend in runner.BACKENDS:
            for engine in runner.ENGINES:
                with self.subTest(backend=backend,engine=engine),TemporaryDirectory() as directory:
                    job=make_job(Path(directory),backend,engine)
                    with patch.dict(os.environ,{},clear=True):
                        _,env=runner.command(job,job.output/'run-config.json')
                    self.assertNotIn('JAVA_TOOL_OPTIONS',env)
                    if engine=='A MATLAB':
                        self.assertEqual(env['MORSTORM_GUI_CONFIG'],str(job.output/'run-config.json'))

    @patch('java_memory.physical_memory_bytes', return_value=16*1024**3)
    def test_native_thunderstorm_operations_apply_configured_heap(self, _memory):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            job=make_job(root)
            job.config['postfit']={'formula':None,'density':True}
            with patch.dict(os.environ,{},clear=True):
                _,env=runner.command(job,job.output/'run-config.json')
            self.assertEqual(env['JAVA_TOOL_OPTIONS'],'-Xmx8192m')
            with patch.dict(os.environ,{'JAVA_TOOL_OPTIONS':'-Xmx2g'},clear=True):
                _,env=runner.command(job,job.output/'run-config.json')
            self.assertEqual(env['JAVA_TOOL_OPTIONS'],'-Xmx8192m')
            picasso=make_job(root,'Picasso')
            picasso.config['postfit']={'min_photons':0}
            with patch.dict(os.environ,{},clear=True):
                _,env=runner.command(picasso,picasso.output/'run-config.json')
            self.assertNotIn('JAVA_TOOL_OPTIONS',env)

    @patch('java_memory.physical_memory_bytes', return_value=16*1024**3)
    def test_native_localization_and_reconstruction_still_add_java_options(self, _memory):
        for backend,modules in (('ThunderSTORM',('localize',)),('Picasso',('reconstruct',))):
            with self.subTest(backend=backend,modules=modules),TemporaryDirectory() as directory:
                job=replace(make_job(Path(directory),backend),modules=modules)
                with patch.dict(os.environ,{},clear=True):
                    _,env=runner.command(job,job.output/'run-config.json')
                self.assertEqual(env['JAVA_TOOL_OPTIONS'],'-Xmx8192m')


if __name__=='__main__':
    unittest.main()
