"""Workers and MATLAB's Python helpers share a writable Numba cache."""
from dataclasses import replace
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'gui'))
import runner


def make_job(root, engine):
    config = {'parameter_preset':'Picasso', 'local_b_provider_dir':str(root/'providers'),
              'drift':{'official':{'matlab_executable':'configured-matlab'}}}
    return runner.Job(engine, root/'input.hdf5', False, ('postfit',), config,
                      root/'results'/'morstorm-first')


class WorkerEnvironment(unittest.TestCase):
    def test_default_cache_is_writable_output_adjacent_and_shared_across_runs(self):
        for engine in runner.ENGINES:
            for inherited in ({}, {'NUMBA_CACHE_DIR':''}):
                with self.subTest(engine=engine, inherited=inherited), TemporaryDirectory() as directory:
                    root = Path(directory)
                    job = make_job(root, engine)
                    with patch.dict(os.environ, {'MORSTORM_ENV_TEST':'inherited', **inherited}, clear=True):
                        args, env = runner.command(job, job.output/'run-config.json')
                        expected = job.output.parent/'.morstorm-numba-cache'
                        self.assertEqual(env['NUMBA_CACHE_DIR'], str(expected))
                        self.assertTrue(expected.is_dir())
                        self.assertFalse(job.output.exists())
                        probe = expected/'write-probe.txt'
                        probe.write_text('persistent cache', encoding='utf-8')
                        next_job = replace(job, output=job.output.with_name('morstorm-second'))
                        _, next_env = runner.command(next_job, next_job.output/'run-config.json')
                    self.assertEqual(next_env['NUMBA_CACHE_DIR'], env['NUMBA_CACHE_DIR'])
                    self.assertEqual(probe.read_text(encoding='utf-8'), 'persistent cache')
                    self.assertEqual(env['MORSTORM_ENV_TEST'], 'inherited')
                    if engine == 'A MATLAB':
                        self.assertEqual(args[0], 'configured-matlab')
                        self.assertEqual(env['MORSTORM_GUI_CONFIG'], str(job.output/'run-config.json'))

    def test_explicit_nonempty_cache_environment_is_preserved_exactly(self):
        for engine in runner.ENGINES:
            with self.subTest(engine=engine), TemporaryDirectory() as directory:
                root = Path(directory)
                job = make_job(root, engine)
                explicit = str(root/'user cache with spaces')+os.sep
                with patch.dict(os.environ, {'NUMBA_CACHE_DIR':explicit}, clear=True):
                    _, env = runner.command(job, job.output/'run-config.json')
                self.assertEqual(env['NUMBA_CACHE_DIR'], explicit)
                self.assertFalse(Path(explicit).exists())
                self.assertFalse((job.output.parent/'.morstorm-numba-cache').exists())


if __name__ == '__main__':
    unittest.main()
