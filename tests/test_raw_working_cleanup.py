"""Working raw TIFFs are disposable; final results remain reusable without them."""
from contextlib import contextmanager
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'gui'))
import runner
from result_artifacts import validate_artifacts


class FinishedProcess:
    def __init__(self, code=0):
        self.stdout = io.StringIO('')
        self.code = code

    def poll(self):
        return self.code

    def wait(self):
        return self.code


class RawWorkingCleanup(unittest.TestCase):
    def job(self, root, crop=True):
        source = root/'input.tif'
        tifffile.imwrite(source, np.arange(5*8*8, dtype=np.uint16).reshape(5, 8, 8),
                         photometric='minisblack', metadata={'axes': 'TYX'})
        profile = runner.load_profile('raw', 'ThunderSTORM', 'meanshift')
        profile.config['raw_skip_frames'] = 1
        if crop:
            profile.config['raw_crop'] = {'left': 25, 'top': 25, 'right': 75, 'bottom': 75}
        job = runner.make_job(profile, 'B Python', str(source), False, ('localize',),
                              str(root/'runs'), 100, 8, None, 10)
        job.output.mkdir(parents=True)
        return job

    def worker(self, job, seen, *, code=0, cancel=None):
        @contextmanager
        def process(_args, _env):
            config = json.loads((job.output/'run-config.json').read_text(encoding='utf-8'))
            working = Path(config['crop_applied']['working_tiff'])
            seen.append(working)
            self.assertTrue(working.is_file())
            self.assertFalse(working.is_relative_to(job.output))
            with tifffile.TiffFile(working) as image:
                self.assertEqual(len(image.pages), 4)
                self.assertEqual(image.pages[0].shape, (4, 4) if 'raw_crop' in config else (8, 8))
            (job.output/'localized.csv').write_text('frame,x [nm],y [nm]\n2,200,200\n', encoding='utf-8')
            runner.save_json(job.output/'stage-result.json',
                             {'localization': {'backend': 'thunderstorm', 'output': 'localized.csv'},
                              'localizations': 1, 'last_frame': 2})
            if cancel is not None:
                cancel()
            try:
                yield FinishedProcess(code), lambda: None
            finally:
                # Cleanup must happen after readers/the worker tree are closed.
                self.assertTrue(working.exists())
        return process

    def assert_removed(self, job, original, seen):
        self.assertEqual(job.source.read_bytes(), original)
        self.assertTrue(seen)
        for working in seen:
            self.assertFalse(working.exists())
            self.assertFalse(working.parent.exists())
        self.assertFalse(list(job.output.rglob('*.tif')))
        report = json.loads((job.output/'raw-working-file.json').read_text(encoding="utf-8"))
        self.assertEqual(report['cleanup_status'], 'removed')
        self.assertFalse(report['retained'])

    def test_success_and_resume_without_crop_or_trimmed_tiff(self):
        for crop in (True, False):
            with self.subTest(crop=crop), TemporaryDirectory() as directory:
                job = self.job(Path(directory), crop=crop)
                original = job.source.read_bytes()
                seen = []
                with patch.object(runner, 'command', return_value=([], {})), \
                        patch.object(runner, 'worker_process', side_effect=self.worker(job, seen)):
                    result = runner.run_item(job, job.source, job.output, lambda *_: None, Event())
                self.assert_removed(job, original, seen)
                crop_metadata = result['raw_crop']
                self.assertEqual(crop_metadata['first_original_frame_1based'], 2)
                self.assertTrue(crop_metadata['working_tiff_temporary'])
                self.assertFalse(crop_metadata['working_tiff_retained'])
                self.assertEqual(crop_metadata['working_tiff_cleanup_status'], 'removed')
                config = json.loads((job.output/'run-config.json').read_text(encoding="utf-8"))
                snapshot = json.loads((job.output/'parameters.json').read_text(encoding="utf-8"))
                self.assertEqual(config['crop_applied'], crop_metadata)
                self.assertEqual(snapshot['crop_applied'], crop_metadata)
                self.assertNotIn(seen[0].name, result['resume_artifacts'])
                self.assertTrue(validate_artifacts(job.output, config, result, result))
                # Inventories hash the final cleanup-aware snapshots.
                self.assertEqual(result['resume_artifacts']['parameters.json']['sha256'],
                                 runner.fingerprint(job.output/'parameters.json', Event()))

    def test_worker_failure_still_deletes_working_tiff(self):
        with TemporaryDirectory() as directory:
            job = self.job(Path(directory))
            original, seen = job.source.read_bytes(), []
            with patch.object(runner, 'command', return_value=([], {})), \
                    patch.object(runner, 'worker_process', side_effect=self.worker(job, seen, code=1)):
                with self.assertRaisesRegex(RuntimeError, 'Exit code 1'):
                    runner.run_item(job, job.source, job.output, lambda *_: None, Event())
            self.assert_removed(job, original, seen)
            self.assertFalse(json.loads((job.output/'parameters.json').read_text(encoding="utf-8"))['crop_applied']['working_tiff_retained'])

    def test_cancellation_and_timeout_delete_working_tiff(self):
        for timeout in (False, True):
            with self.subTest(timeout=timeout), TemporaryDirectory() as directory:
                job = self.job(Path(directory))
                original, seen = job.source.read_bytes(), []
                now = [100.0]
                with patch.object(runner, 'monotonic', side_effect=lambda: now[0]):
                    control = runner.FileDeadline(Event(), 1/60 if timeout else 0)
                    def stop():
                        if timeout:
                            now[0] += 2
                        else:
                            control.cancel.set()
                    with patch.object(runner, 'command', return_value=([], {})), \
                            patch.object(runner, 'worker_process', side_effect=self.worker(job, seen, cancel=stop)):
                        with self.assertRaises(runner.JobCancelled):
                            runner.run_item(job, job.source, job.output, lambda *_: None, control)
                    self.assertEqual(control.timed_out, timeout)
                self.assert_removed(job, original, seen)

    def test_failed_crop_partial_is_removed_without_touching_input(self):
        with TemporaryDirectory() as directory:
            job = self.job(Path(directory))
            original, seen = job.source.read_bytes(), []
            def fail_crop(_source, working, *_args):
                partial = working.with_suffix('.partial')
                partial.write_bytes(b'incomplete TIFF')
                seen.append(partial)
                raise RuntimeError('crop write failed')
            with patch.object(runner.raw_crop, 'crop_tiff', side_effect=fail_crop):
                with self.assertRaisesRegex(RuntimeError, 'crop write failed'):
                    runner.run_item(job, job.source, job.output, lambda *_: None, Event())
            self.assert_removed(job, original, seen)

    def test_cleanup_record_write_failure_preserves_original_worker_error(self):
        with TemporaryDirectory() as directory:
            job = self.job(Path(directory))
            original, seen = job.source.read_bytes(), []
            save_json = runner.save_json
            def full_disk(path, value):
                if path.name == 'raw-working-file.json':
                    raise OSError('result disk full')
                return save_json(path, value)
            with patch.object(runner, 'save_json', side_effect=full_disk), \
                    patch.object(runner, 'command', return_value=([], {})), \
                    patch.object(runner, 'worker_process', side_effect=self.worker(job, seen, code=1)):
                with self.assertRaisesRegex(RuntimeError, 'Exit code 1'):
                    runner.run_item(job, job.source, job.output, lambda *_: None, Event())
            self.assertEqual(job.source.read_bytes(), original)
            self.assertTrue(seen)
            self.assertFalse(seen[0].parent.exists())

    def test_transient_windows_handle_is_retried_before_recording_success(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            job = self.job(root)
            original, seen = job.source.read_bytes(), []
            with TemporaryDirectory(prefix='morstorm-retry-', dir=root) as working:
                class BusyWorkingDirectory:
                    name = working
                    attempts = 0
                    def cleanup(self):
                        self.attempts += 1
                        if self.attempts <= 2:
                            raise PermissionError('reader is closing')
                        import shutil
                        shutil.rmtree(self.name)
                temporary = BusyWorkingDirectory()
                with patch.object(runner, 'TemporaryDirectory', return_value=temporary), \
                        patch.object(runner, 'sleep') as sleep, \
                        patch.object(runner, 'command', return_value=([], {})), \
                        patch.object(runner, 'worker_process', side_effect=self.worker(job, seen)):
                    result = runner.run_item(job, job.source, job.output, lambda *_: None, Event())
                self.assertEqual(temporary.attempts, 3)
                self.assertEqual([call.args[0] for call in sleep.call_args_list], [.1, .2])
                self.assertFalse(result['raw_crop']['working_tiff_retained'])
            self.assert_removed(job, original, seen)

    def test_persistent_cleanup_error_is_reported_honestly(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            job = self.job(root)
            original, seen = job.source.read_bytes(), []
            with TemporaryDirectory(prefix='morstorm-locked-', dir=root) as working:
                class LockedWorkingDirectory:
                    name = working
                    def cleanup(self):
                        raise PermissionError('still in use')
                with patch.object(runner, 'TemporaryDirectory', return_value=LockedWorkingDirectory()), \
                        patch.object(runner, 'sleep') as sleep, \
                        patch.object(runner, 'command', return_value=([], {})), \
                        patch.object(runner, 'worker_process', side_effect=self.worker(job, seen)):
                    with self.assertRaisesRegex(RuntimeError, 'Temporary raw TIFF cleanup failed'):
                        runner.run_item(job, job.source, job.output, lambda *_: None, Event())
                self.assertEqual(sleep.call_count, 4)
                report = json.loads((job.output/'raw-working-file.json').read_text(encoding='utf-8'))
                self.assertTrue(report['retained'])
                self.assertEqual(report['cleanup_status'], 'failed')
                self.assertTrue(Path(working).exists())
            self.assertEqual(job.source.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
