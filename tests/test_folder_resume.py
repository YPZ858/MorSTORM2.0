"""Folder continuation reuses complete files and retries unfinished work."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'gui'))
import parameters
import runner
import table_stages
from morstorm_b import pipeline
from run_records import save_parameters


class FolderResume(unittest.TestCase):
    def test_preference_defaults_on_is_strict_and_roundtrips_presets(self):
        self.assertIs(runner.folder_skip_completed({}),True)
        for value in (True,False):
            self.assertIs(runner.folder_skip_completed({'folder_skip_completed':value}),value)
        for value in ('true','false',0,1,None,[],{}):
            with self.subTest(invalid=value),self.assertRaises(ValueError):
                runner.folder_skip_completed({'folder_skip_completed':value})
        with TemporaryDirectory() as directory:
            path=Path(directory)/'preset.json'
            profile=self.profile()
            profile.config['folder_skip_completed']=False
            runner.save_json(path,parameters.export_preset(profile,('postfit',),103.5,8,10))
            restored,modules=parameters.import_preset(path,'ThunderSTORM')
            self.assertEqual(modules,('postfit',))
            self.assertIs(restored.config['folder_skip_completed'],False)
            old=json.loads(path.read_text(encoding='utf-8'))
            old.pop('folder_skip_completed')
            runner.save_json(path,old)
            restored,_=parameters.import_preset(path,'ThunderSTORM')
            self.assertIs(restored.config['folder_skip_completed'],True)

    def inputs(self, root, names=('a.csv','b.csv','c.csv')):
        source=root/'inputs'
        source.mkdir()
        for index,name in enumerate(names):
            (source/name).write_text('frame,x [nm],y [nm]\n'
                                     f'1,{100+index},200\n2,{101+index},201\n',encoding='utf-8')
        return source

    def profile(self):
        profile=runner.load_profile('cached','ThunderSTORM','meanshift')
        for panel in ('ThunderSTORM pre-drift','ThunderSTORM postfit'):
            parameters.set_values(profile.config,panel,parameters.values(profile.config,panel))
        return profile

    def job(self, root, source, *, profile=None, engine='B Python', modules=('postfit',),
            skip=True, folder=True, timeout=0, continue_errors=False, pixel=103.5):
        profile=profile or self.profile()
        profile.config['folder_skip_completed']=skip
        profile.config['file_timeout_minutes']=timeout
        profile.config['continue_on_error']=continue_errors
        return runner.make_job(profile,engine,str(source),folder,modules,str(root/'runs'),pixel,8,None,10)

    def worker(self, attempted, failing=()):
        def execute(job, source, folder, notify, control):
            attempted.append(source.name)
            config=runner.file_config(job,source,folder)
            runner.save_json(folder/'run-config.json',config)
            save_parameters(folder,config)
            inp=config['input']
            result={}
            for stage in job.modules:
                self.assertIn(stage,('pre_drift_postfit','postfit'))
                inp,result[stage]=table_stages.run(pipeline,stage,inp,config,folder)
            table=pipeline.read_localizations(inp['path'],inp).table
            result.update(localizations=len(table),last_frame=int(table.frame.max()))
            runner.save_json(folder/'stage-result.json',result)
            # Even complete-looking artifacts do not turn a failed run into a
            # reusable success: an integrity check may fail after output writes.
            if source.name in failing:
                raise RuntimeError('fixture input failure')
            from result_artifacts import completion_record
            inventory=completion_record(folder,config,result,
                                         fingerprint=lambda path:runner.fingerprint(path,control))
            return {**result,'input_sha256':runner.fingerprint(source,control),**inventory}
        return execute

    def run_job(self, job, *, failing=(), notify=None):
        attempted=[]
        events=[]
        def record(kind,value):
            events.append((kind,value))
            if notify is not None:
                notify(kind,value)
        with patch.object(runner,'run_item',side_effect=self.worker(attempted,failing)):
            runner.run(job,record)
        self.assertEqual(events[-1][0],'complete',events[-1])
        return json.loads((job.output/'batch-report.json').read_text(encoding='utf-8')),attempted,events

    def assert_skips(self, job, report, names):
        skipped=[item for item in report['files'] if item['status']=='skipped_complete']
        self.assertEqual([Path(item['source']).name for item in skipped],list(names))
        self.assertEqual(report['skipped'],len(names))
        for item in skipped:
            wrapper=job.output/item['output']
            reused=Path(item['reused_from'])
            self.assertTrue(reused.is_dir())
            self.assertNotEqual(wrapper,reused)
            self.assertEqual((item['localizations'],item['last_frame']),(2,2))
            manifest=json.loads((wrapper/'manifest.json').read_text(encoding='utf-8'))
            self.assertEqual(manifest['status'],'skipped_complete')
            self.assertEqual(Path(manifest['reused_from']),reused)
            self.assertTrue((wrapper/'run-config.json').is_file())
            self.assertTrue((wrapper/'parameters.json').is_file())
            self.assertFalse((wrapper/'postfit.csv').exists())

    def test_resume_retries_failed_and_unstarted_then_reuses_through_skip_wrappers(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);source=self.inputs(root)
            first=self.job(root,source)
            report,attempted,_=self.run_job(first,failing={'b.csv'})
            self.assertEqual(attempted,['a.csv','b.csv'])
            self.assertEqual((report['completed'],report['failed'],report['unstarted']),(1,1,1))
            self.assertEqual(report['status'],'stopped_on_error')
            original=first.output/report['files'][0]['output']
            original_bytes=(original/'postfit.csv').read_bytes()
            second=self.job(root,source)
            report,attempted,events=self.run_job(second)
            self.assertEqual(attempted,['b.csv','c.csv'])
            self.assertEqual((report['completed'],report['failed'],report['unstarted']),(2,0,0))
            self.assertEqual(report['status'],'complete')
            self.assert_skips(second,report,['a.csv'])
            self.assertEqual(len([event for event,_ in events if event=='file_done']),3)
            self.assertEqual(len([event for event,_ in events if event=='reuse']),1)
            self.assertEqual((original/'postfit.csv').read_bytes(),original_bytes)
            third=self.job(root,source)
            report,attempted,_=self.run_job(third)
            self.assertEqual(attempted,[])
            self.assertEqual(report['completed'],0)
            self.assertEqual(report['status'],'complete')
            self.assert_skips(third,report,['a.csv','b.csv','c.csv'])
            self.assertEqual((original/'postfit.csv').read_bytes(),original_bytes)

    def test_disabled_resume_and_single_file_always_execute_again(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);source=self.inputs(root,('a.csv','b.csv'))
            self.run_job(self.job(root,source))
            forced=self.job(root,source,skip=False)
            report,attempted,_=self.run_job(forced)
            self.assertEqual(attempted,['a.csv','b.csv'])
            self.assertEqual(report['completed'],2)
            self.assertEqual(report['skipped'],0)
            single=self.job(root,source/'a.csv',folder=False)
            report,attempted,_=self.run_job(single)
            self.assertEqual(attempted,['a.csv'])
            self.assertEqual((report['completed'],report['skipped']),(1,0))

    def test_operational_settings_do_not_invalidate_matching_results(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);source=self.inputs(root,('a.csv','b.csv'))
            self.run_job(self.job(root,source))
            second=self.job(root,source,timeout=10,continue_errors=True)
            report,attempted,_=self.run_job(second)
            self.assertEqual(attempted,[])
            self.assertEqual(report['status'],'complete')
            self.assert_skips(second,report,['a.csv','b.csv'])
            self.assertEqual(report['file_timeout_minutes'],10)
            self.assertIs(report['continue_on_error'],True)

    def test_changed_input_reprocesses_only_the_changed_file(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);source=self.inputs(root,('a.csv','b.csv'))
            self.run_job(self.job(root,source))
            changed=source/'b.csv'
            previous=changed.stat()
            with changed.open('a',encoding='utf-8') as handle:
                handle.write('3,102,202\n')
            os.utime(changed,ns=(previous.st_atime_ns,previous.st_mtime_ns+1_000_000_000))
            second=self.job(root,source)
            report,attempted,_=self.run_job(second)
            self.assertEqual(attempted,['b.csv'])
            self.assert_skips(second,report,['a.csv'])
            completed=next(item for item in report['files'] if item['status']=='complete')
            self.assertEqual((completed['localizations'],completed['last_frame']),(3,3))

    def test_changed_parameters_modules_or_engine_require_new_execution(self):
        cases=({'pixel':110}, {'modules':('pre_drift_postfit','postfit')}, {'engine':'A Python'})
        for change in cases:
            with self.subTest(change=change),TemporaryDirectory() as directory:
                root=Path(directory);source=self.inputs(root,('a.csv','b.csv'))
                self.run_job(self.job(root,source))
                report,attempted,_=self.run_job(self.job(root,source,**change))
                self.assertEqual(attempted,['a.csv','b.csv'])
                self.assertEqual((report['completed'],report['skipped']),(2,0))

    def test_missing_empty_or_invalid_completed_results_are_reprocessed(self):
        for damage in ('missing_table','empty_table','broken_stage_result'):
            with self.subTest(damage=damage),TemporaryDirectory() as directory:
                root=Path(directory);source=self.inputs(root,('a.csv','b.csv'))
                first=self.job(root,source)
                report,_,_=self.run_job(first)
                output=first.output/report['files'][0]['output']
                if damage=='missing_table':
                    (output/'postfit.csv').unlink()
                elif damage=='empty_table':
                    (output/'postfit.csv').write_bytes(b'')
                else:
                    (output/'stage-result.json').write_text('{bad json',encoding='utf-8')
                second=self.job(root,source)
                report,attempted,_=self.run_job(second)
                self.assertEqual(attempted,['a.csv'])
                self.assert_skips(second,report,['b.csv'])
                self.assertEqual(report['completed'],1)

    def test_user_stop_after_a_skip_keeps_remaining_files_unstarted(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);source=self.inputs(root,('a.csv','b.csv'))
            self.run_job(self.job(root,source))
            second=self.job(root,source)
            cancel=Event();events=[];attempted=[]
            def notify(kind,value):
                events.append((kind,value))
                if kind=='file_done' and value['status']=='skipped_complete':
                    cancel.set()
            with patch.object(runner,'run_item',side_effect=self.worker(attempted)):
                runner.run(second,notify,cancel)
            self.assertEqual(events[-1][0],'complete',events[-1])
            report=events[-1][1]
            self.assertEqual(report['status'],'cancelled')
            self.assertEqual((report['completed'],report['skipped'],report['unstarted']),(0,1,1))
            self.assertEqual(attempted,[])

    def test_timeout_during_skip_recording_is_counted_and_next_file_is_reused(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);source=self.inputs(root,('a.csv','b.csv'))
            self.run_job(self.job(root,source))
            second=self.job(root,source,timeout=1)
            clock=[100.]
            expired=[False]
            def recording(folder,config):
                save_parameters(folder,config)
                if Path(folder).parent==second.output and not expired[0]:
                    expired[0]=True
                    clock[0]+=61
            with patch.object(runner,'monotonic',side_effect=lambda:clock[0]), \
                    patch('run_records.save_parameters',side_effect=recording):
                report,attempted,_=self.run_job(second)
            self.assertEqual(attempted,[])
            self.assertEqual(report['status'],'completed_with_failures')
            self.assertEqual((report['completed'],report['skipped'],report['timed_out'],report['failed']),
                             (0,1,1,0))
            self.assertEqual([item['status'] for item in report['files']],['timed_out','skipped_complete'])
            self.assert_skips(second,report,['b.csv'])


if __name__=='__main__':
    unittest.main()
