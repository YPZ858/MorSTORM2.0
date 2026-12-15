"""Run-button regressions without a display or native microscopy backends."""
from copy import deepcopy
from pathlib import Path
from queue import Queue
import sys
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'gui'))
import app
import parameters
import runner


class Value:
    def __init__(self, value=''):
        self.value=value

    def get(self):
        return self.value

    def set(self, value):
        self.value=value


class StartCleanup(unittest.TestCase):
    def workspace(self, backend='ThunderSTORM', engine='B Python'):
        profile=runner.load_profile('cached', backend, 'meanshift')
        for panel in (f'{backend} pre-drift', f'{backend} postfit'):
            parameters.set_values(profile.config, panel, parameters.values(profile.config, panel))
        modules=('pre_drift_postfit', 'drift', 'postfit')
        return SimpleNamespace(
            running=False, profile=profile, sync=Mock(),
            persist_fiji=Mock(return_value=True), selected=lambda:modules,
            persist_java_memory=Mock(return_value=True),
            version=Value(engine[0]), a_entry=Value(engine.split(' ',1)[1]),
            source=Value('input.csv'), folder_mode=Mock(return_value=False),
            output=Value('unit-results'), pixel=Value('103.5'), period=Value('8'),
            render_pixel=Value('10'), phase=Value(), detail=Value(), file_time_text=Value(),
            update_elapsed=Mock(), cancel=Event(), stop_button=Mock(),
            offsets={'old':10}, result_path=Value(), progress=Mock(),
            open_job=Mock(), open_file=Mock(), controls=[Mock(),Mock()], log=Mock(),
            queue=Queue(), edit_parameters=Mock(), t=lambda text,**values:text.format(**values),
        )

    def dispatch(self, workspace):
        before=deepcopy(workspace.profile.config)
        make_job=runner.make_job
        with patch.object(app.runner,'make_job',wraps=make_job) as make, \
                patch.object(app,'Thread') as thread:
            app.Workspace.start(workspace)
        workspace.edit_parameters.assert_not_called()
        self.assertTrue(workspace.running)
        make.assert_called_once()
        thread.assert_called_once()
        thread.return_value.start.assert_called_once()
        self.assertIs(thread.call_args.kwargs['target'],runner.run)
        self.assertIs(thread.call_args.kwargs['args'][0],workspace.job)
        self.assertIs(thread.call_args.kwargs['args'][2],workspace.cancel)
        thread.call_args.kwargs['args'][1]('stage','drift')
        self.assertEqual(workspace.queue.get_nowait(),('stage','drift'))
        self.assertEqual(workspace.profile.config,before)
        self.assertEqual(workspace.job.modules,workspace.selected())
        for section in ('pre_drift_postfit','postfit'):
            self.assertEqual(workspace.job.config[section],before[section])
            self.assertEqual(workspace.job_preset[section],before[section])

    def test_empty_cleanup_groups_dispatch_without_reopening_parameters_in_all_engines(self):
        for backend in runner.BACKENDS:
            for engine in runner.ENGINES:
                with self.subTest(backend=backend,engine=engine):
                    workspace=self.workspace(backend,engine)
                    self.dispatch(workspace)

    def test_blank_formula_preserves_independent_selected_operations_and_zero_photon_bound(self):
        cases=(('ThunderSTORM','pre_drift_postfit','density',True),
               ('ThunderSTORM','pre_drift_postfit','duplicates',True),
               ('ThunderSTORM','postfit','merge',True),
               ('Picasso','pre_drift_postfit','min_photons',0),
               ('Picasso','postfit','max_precision_nm',20))
        for backend,section,key,value in cases:
            with self.subTest(backend=backend,section=section,key=key):
                workspace=self.workspace(backend)
                workspace.profile.config[section][key]=value
                self.dispatch(workspace)
                self.assertEqual(workspace.job.config[section][key],value)

    def test_invalid_source_still_blocks_dispatch_without_opening_parameters(self):
        workspace=self.workspace()
        workspace.source.set('')
        make_job=runner.make_job
        with patch.object(app.runner,'make_job',wraps=make_job) as make, \
                patch.object(app,'Thread') as thread:
            app.Workspace.start(workspace)
        self.assertFalse(workspace.running)
        self.assertEqual(workspace.phase.get(),'Check settings')
        self.assertIn('input',workspace.detail.get())
        make.assert_called_once()
        thread.assert_not_called()
        workspace.edit_parameters.assert_not_called()

    def test_an_active_run_cannot_dispatch_again(self):
        workspace=self.workspace()
        workspace.running=True
        with patch.object(app.runner,'make_job') as make, patch.object(app,'Thread') as thread:
            app.Workspace.start(workspace)
        workspace.sync.assert_not_called()
        workspace.persist_fiji.assert_not_called()
        workspace.edit_parameters.assert_not_called()
        make.assert_not_called()
        thread.assert_not_called()


if __name__=='__main__':
    unittest.main()
