"""Per-file limits stop the process tree and preserve the rest of a batch."""
import ctypes
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'gui'))
import runner


class Clock:
    def __init__(self):
        self.value = 100.0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


def make_job(root, names=('a.csv', 'b.csv'), timeout=1 / 60, continue_errors=False):
    source = root / 'inputs'
    source.mkdir()
    for name in names:
        (source / name).write_text('frame,x [nm],y [nm]\n1,0,0\n', encoding='utf-8')
    config = {'input': {'pixel_size_nm': 160}, 'modules': [],
              'execution_engine': 'B Python', 'parameter_preset': 'ThunderSTORM',
              'file_timeout_minutes': timeout, 'continue_on_error': continue_errors}
    return runner.Job('B Python', source if len(names) > 1 else source / names[0],
                      len(names) > 1, (), config, root / 'results')


def read_report(job):
    return json.loads((job.output / 'batch-report.json').read_text(encoding='utf-8'))


def process_is_running(pid):
    if os.name == 'nt':
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
                raise ctypes.WinError(ctypes.get_last_error())
            return code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # An adopted, terminated descendant may remain a zombie until init reaps it.
    status = Path(f'/proc/{pid}/stat')
    return not status.exists() or status.read_text().split()[2] != 'Z'


class PerFileTimeout(unittest.TestCase):
    def test_raw_pre_cleanup_defers_final_timeline_constraints(self):
        import numpy as np
        import tifffile
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'input.tif'
            tifffile.imwrite(source, np.zeros((101, 4, 4), dtype=np.uint16),
                             photometric='minisblack', metadata={'axes': 'TYX'})
            config = {'input': {'path': str(source)},
                      'modules': ['localize', 'pre_drift_postfit', 'drift'],
                      'localization': {'backend': 'thunderstorm'},
                      'drift': {'method': 'aim', 'segment_frames': 50}}
            self.assertEqual(runner.inspect_input(config), 101)
            config['modules'].remove('pre_drift_postfit')
            with self.assertRaisesRegex(ValueError, 'incompatible'):
                runner.inspect_input(config)

    def test_pre_and_post_cleanup_require_the_selected_backend_table_format(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a.csv').touch()
            (root / 'b.hdf5').touch()
            for stage in ('pre_drift_postfit', 'postfit'):
                for backend, expected in (('ThunderSTORM', 'a.csv'), ('Picasso', 'b.hdf5')):
                    with self.subTest(stage=stage, backend=backend):
                        job = runner.Job('B Python', root, True, (stage,),
                                         {'parameter_preset': backend}, root / 'results')
                        self.assertEqual([path.name for path in runner.inputs(job)], [expected])

    def test_config_accepts_zero_and_fractional_minutes_and_rejects_invalid_limits(self):
        self.assertEqual(runner.file_timeout_minutes({}), 0)
        self.assertEqual(runner.file_timeout_minutes({'file_timeout_minutes': '1.25'}), 1.25)
        for value in (-1, 'invalid', None, True, float('inf'), float('nan'), 1e308):
            with self.subTest(value=value), self.assertRaises(ValueError):
                runner.file_timeout_minutes({'file_timeout_minutes': value})

    def test_continue_on_error_requires_an_explicit_boolean(self):
        self.assertFalse(runner.continue_on_error({}))
        for value in (False, True):
            self.assertIs(runner.continue_on_error({'continue_on_error': value}), value)
        for value in ('true', 'false', '', 0, 1, None, [], {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                runner.continue_on_error({'continue_on_error': value})

    def test_default_stops_on_first_or_middle_ordinary_failure(self):
        for fail_at in ('a.csv', 'b.csv'):
            with self.subTest(fail_at=fail_at), tempfile.TemporaryDirectory() as directory:
                job = make_job(Path(directory), ('a.csv', 'b.csv', 'c.csv'))
                attempted = []
                events = []

                def item(_job, source, _folder, _notify, _control):
                    attempted.append(source.name)
                    if source.name == fail_at:
                        raise RuntimeError('bad input')
                    return {'localizations': 10, 'last_frame': 5}

                with patch.object(runner, 'check_dependencies'), patch('run_records.save_parameters'), \
                        patch.object(runner, 'run_item', side_effect=item):
                    runner.run(job, lambda kind, value: events.append((kind, value)))
                report = read_report(job)
                completed = 0 if fail_at == 'a.csv' else 1
                self.assertEqual(len(attempted), completed + 1)
                self.assertEqual(report['status'], 'stopped_on_error')
                self.assertTrue(report['stopped_on_error'])
                self.assertFalse(report['continue_on_error'])
                self.assertEqual((report['completed'], report['failed'], report['timed_out'],
                                  report['cancelled'], report['unstarted']), (completed, 1, 0, 0, 2-completed))
                failed = job.output / report['files'][-1]['output']
                manifest = json.loads((failed / 'manifest.json').read_text())
                self.assertEqual(manifest['status'], 'failed')
                self.assertEqual(manifest['error'], 'bad input')
                self.assertIn('bad input', (failed / 'console.log').read_text())
                self.assertEqual(events[-2][0], 'file_done')
                self.assertEqual(events[-1][0], 'complete')

    def test_enabled_continuation_attempts_all_files_even_when_all_fail(self):
        for failing in (('a.csv',), ('b.csv',), ('a.csv', 'b.csv', 'c.csv')):
            with self.subTest(failing=failing), tempfile.TemporaryDirectory() as directory:
                job = make_job(Path(directory), ('a.csv', 'b.csv', 'c.csv'), continue_errors=True)
                attempted = []

                def item(_job, source, _folder, _notify, _control):
                    attempted.append(source.name)
                    if source.name in failing:
                        raise RuntimeError('bad input')
                    return {'localizations': 10, 'last_frame': 5}

                with patch.object(runner, 'check_dependencies'), patch('run_records.save_parameters'), \
                        patch.object(runner, 'run_item', side_effect=item):
                    runner.run(job, lambda *_: None)
                report = read_report(job)
                self.assertEqual(attempted, ['a.csv', 'b.csv', 'c.csv'])
                self.assertEqual(report['status'], 'completed_with_failures')
                self.assertFalse(report['stopped_on_error'])
                self.assertTrue(report['continue_on_error'])
                self.assertEqual((report['completed'], report['failed'], report['unstarted']),
                                 (3-len(failing), len(failing), 0))

    def test_cancel_arriving_on_failed_file_done_still_takes_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            job = make_job(Path(directory), ('a.csv', 'b.csv', 'c.csv'))
            cancel = Event()

            def notify(kind, _value):
                if kind == 'file_done':
                    cancel.set()

            with patch.object(runner, 'check_dependencies'), patch('run_records.save_parameters'), \
                    patch.object(runner, 'run_item', side_effect=RuntimeError('bad input')):
                runner.run(job, notify, cancel)
            report = read_report(job)
            self.assertEqual(report['status'], 'cancelled')
            self.assertFalse(report['stopped_on_error'])
            self.assertEqual((report['failed'], report['unstarted']), (1, 2))

    def test_wait_stops_at_the_deadline_without_mutating_global_cancel(self):
        clock = Clock()
        cancel = Event()
        waits = []

        def wait(seconds):
            waits.append(seconds)
            clock.advance(seconds)
            return False

        with patch.object(runner, 'monotonic', clock), patch.object(cancel, 'wait', side_effect=wait):
            control = runner.FileDeadline(cancel, 1 / 60)
            self.assertFalse(control.wait(.25))
            self.assertTrue(control.wait(20))
            self.assertEqual(waits, [.25, .75])
            self.assertTrue(control.timed_out)
            self.assertFalse(cancel.is_set())

    def test_timeout_continues_folder_and_records_limit_and_elapsed_time(self):
        clock = Clock()
        cancel = Event()
        events = []

        def item(_job, source, _folder, _notify, control):
            if source.name == 'a.csv':
                clock.advance(2)
                self.assertTrue(control.is_set())
                raise runner.JobCancelled()
            self.assertFalse(control.is_set())
            return {'localizations': 10, 'last_frame': 5}

        with tempfile.TemporaryDirectory() as directory:
            job = make_job(Path(directory))
            with patch.object(runner, 'monotonic', clock), patch.object(runner, 'check_dependencies'), \
                    patch('run_records.save_parameters'), patch.object(runner, 'run_item', side_effect=item):
                runner.run(job, lambda kind, value: events.append((kind, value)), cancel)
            report = read_report(job)
            self.assertEqual(report['status'], 'completed_with_failures')
            self.assertEqual((report['completed'], report['failed'], report['timed_out'],
                              report['cancelled'], report['unstarted']), (1, 0, 1, 0, 0))
            self.assertFalse(cancel.is_set())
            first = report['files'][0]
            manifest = json.loads((job.output / first['output'] / 'manifest.json').read_text())
            self.assertEqual(first['status'], 'timed_out')
            self.assertEqual(first['elapsed_seconds'], 2)
            self.assertEqual(manifest['file_timeout_minutes'], 1 / 60)
            self.assertEqual(manifest['elapsed_seconds'], 2)
            self.assertIn('timeout', manifest['error'])
            self.assertEqual(events[-1][0], 'complete')

    def test_global_cancellation_takes_precedence_over_timeout(self):
        for error in (runner.JobCancelled(), RuntimeError('interrupted IO')):
            with self.subTest(error=type(error).__name__), tempfile.TemporaryDirectory() as directory:
                clock = Clock()
                cancel = Event()
                job = make_job(Path(directory), ('a.csv', 'b.csv', 'c.csv'))

                def item(_job, source, _folder, _notify, _control):
                    if source.name == 'b.csv':
                        clock.advance(2)
                        cancel.set()
                        raise error
                    return {'localizations': 10, 'last_frame': 5}

                with patch.object(runner, 'monotonic', clock), patch.object(runner, 'check_dependencies'), \
                        patch('run_records.save_parameters'), patch.object(runner, 'run_item', side_effect=item):
                    runner.run(job, lambda *_: None, cancel)
                report = read_report(job)
                self.assertEqual(report['status'], 'cancelled')
                self.assertEqual((report['completed'], report['failed'], report['timed_out'],
                                  report['cancelled'], report['unstarted']), (1, 0, 0, 1, 1))

    def test_zero_disables_timeout_and_preserves_successes(self):
        clock = Clock()

        def item(_job, _source, _folder, _notify, control):
            clock.advance(1e6)
            self.assertFalse(control.is_set())
            return {'localizations': 10, 'last_frame': 5}

        with tempfile.TemporaryDirectory() as directory:
            job = make_job(Path(directory), timeout=0)
            with patch.object(runner, 'monotonic', clock), patch.object(runner, 'check_dependencies'), \
                    patch('run_records.save_parameters'), patch.object(runner, 'run_item', side_effect=item):
                runner.run(job, lambda *_: None)
            report = read_report(job)
            self.assertEqual(report['status'], 'complete')
            self.assertEqual((report['completed'], report['failed'], report['timed_out']), (2, 0, 0))

    def test_a_return_after_the_deadline_is_not_counted_as_success(self):
        clock = Clock()

        def item(*_args):
            clock.advance(2)
            return {'localizations': 10, 'last_frame': 5}

        with tempfile.TemporaryDirectory() as directory:
            job = make_job(Path(directory), ('a.csv',))
            with patch.object(runner, 'monotonic', clock), patch.object(runner, 'check_dependencies'), \
                    patch('run_records.save_parameters'), patch.object(runner, 'run_item', side_effect=item):
                runner.run(job, lambda *_: None)
            report = read_report(job)
            self.assertEqual(report['status'], 'completed_with_failures')
            self.assertEqual((report['completed'], report['failed'], report['timed_out']), (0, 0, 1))

    def test_failure_and_timeout_counts_are_separate(self):
        clock = Clock()

        def item(_job, source, _folder, _notify, _control):
            if source.name == 'a.csv':
                raise RuntimeError('invalid input')
            if source.name == 'b.csv':
                clock.advance(2)
                raise runner.JobCancelled()
            return {'localizations': 10, 'last_frame': 5}

        with tempfile.TemporaryDirectory() as directory:
            job = make_job(Path(directory), ('a.csv', 'b.csv', 'c.csv'), continue_errors=True)
            with patch.object(runner, 'monotonic', clock), patch.object(runner, 'check_dependencies'), \
                    patch('run_records.save_parameters'), patch.object(runner, 'run_item', side_effect=item):
                runner.run(job, lambda *_: None)
            report = read_report(job)
            self.assertEqual(report['status'], 'completed_with_failures')
            self.assertEqual((report['completed'], report['failed'], report['timed_out']), (1, 1, 1))

    def test_expired_blocking_inspection_does_not_start_hashing_or_worker(self):
        clock = Clock()

        def inspect(_config):
            clock.advance(2)
            return 1

        with tempfile.TemporaryDirectory() as directory:
            job = make_job(Path(directory), ('a.csv',))
            job.output.mkdir()
            with patch.object(runner, 'monotonic', clock), patch('run_records.save_parameters'), \
                    patch.object(runner, 'inspect_input', side_effect=inspect), \
                    patch.object(runner, 'fingerprint') as fingerprint, patch.object(runner, 'command') as command:
                control = runner.FileDeadline(Event(), 1 / 60)
                with self.assertRaises(runner.JobCancelled):
                    runner.run_item(job, job.source, job.output, lambda *_: None, control)
                fingerprint.assert_not_called()
                command.assert_not_called()

    def test_real_sleeping_process_tree_is_killed_and_next_file_completes(self):
        with tempfile.TemporaryDirectory() as directory:
            job = make_job(Path(directory))
            clock = Clock()

            def command(_job, config_path):
                config = json.loads(config_path.read_text())
                folder = config_path.parent
                code = (
                    'import json,os,subprocess,sys,time\n'
                    'from pathlib import Path\n'
                    f'folder=Path({str(folder)!r})\n'
                )
                if Path(config['input']['path']).name == 'a.csv':
                    code += (
                        'child=subprocess.Popen([sys.executable,"-c","import time; time.sleep(.9)"])\n'
                        '(folder/"pids.json").write_text(json.dumps([os.getpid(),child.pid]))\n'
                        'print("timeout-test-ready",flush=True)\n'
                        'time.sleep(.9)\n'
                    )
                code += '(folder/"stage-result.json").write_text(json.dumps({"localizations":10,"last_frame":5}))\n'
                return [sys.executable, '-u', '-c', code], os.environ.copy()

            cancel = Event()
            events = []

            def notify(kind, value):
                events.append((kind, value))
                if kind == 'log' and value.strip() == 'timeout-test-ready':
                    # Expire only after startup. The test exercises real tree
                    # termination without relying on machine startup speed.
                    clock.advance(2)

            # The child tests process lifetime and emits no microscopy artifacts.
            with patch.object(runner, 'check_dependencies'), patch('run_records.save_parameters'), \
                    patch.object(runner, 'inspect_input', return_value=1), \
                    patch('result_artifacts.completion_record', return_value={}), \
                    patch.object(runner, 'command', side_effect=command), patch.object(runner, 'monotonic', clock):
                runner.run(job, notify, cancel)
            self.assertEqual(events[-1][0], 'complete', events)
            report = read_report(job)
            self.assertEqual([entry['status'] for entry in report['files']], ['timed_out', 'complete'], report)
            self.assertEqual((report['completed'], report['timed_out'], report['failed']), (1, 1, 0))
            self.assertFalse(cancel.is_set())
            first = job.output / report['files'][0]['output']
            self.assertFalse((first / 'stage-result.json').exists())
            for pid in json.loads((first / 'pids.json').read_text()):
                self.assertFalse(process_is_running(pid), f'Timed-out process {pid} is still running')


if __name__ == '__main__':
    unittest.main()
