"""Completed-file lookup must have matching science, inputs and intact results."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'gui'))
from resume_state import ResumeCancelled, ResumeIndex, scientific_signature, source_identity


def save(path, value):
    path.write_text(json.dumps(value), encoding='utf-8')


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


class ResumeHistory(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.parent = self.root/'results'
        self.parent.mkdir()
        self.source = self.root/'input.csv'
        self.source.write_text('frame,x_nm,y_nm\n1,1,2\n3,3,4\n5,5,6\n')
        self.config = {'schema_version':1, 'input':{'kind':'localizations','path':str(self.source),
                        'format':'csv','pixel_size_nm':100,'frame_base':1},
                       'execution_engine':'B Python','modules':['postfit'],
                       'parameter_preset':'ThunderSTORM','postfit':{'formula':'intensity>0'},
                       'file_timeout_minutes':1,'continue_on_error':False,'folder_skip_completed':True}
        self.validator = Mock(side_effect=lambda folder, *_args:
                              (folder/'output.csv').read_bytes()==self.source.read_bytes())

    def tearDown(self):
        self.temporary.cleanup()

    def history(self, source=None, config=None, *, stat=True, status='complete', batch='morstorm-old'):
        source = self.source if source is None else source
        config = deepcopy(self.config if config is None else config)
        config['input']['path']=str(source)
        folder=self.parent/batch/'001-input'
        folder.mkdir(parents=True)
        result={'postfit':{'output':'output.csv'},'localizations':3,'last_frame':5}
        manifest={**result,'source':str(source),'status':status,'engine':config['execution_engine'],
                  'modules':config['modules'],'input_sha256':digest(source)}
        if stat:
            manifest['source_stat']=source_identity(source)
        save(folder/'run-config.json',config)
        save(folder/'stage-result.json',result)
        save(folder/'manifest.json',manifest)
        (folder/'output.csv').write_bytes(source.read_bytes())
        return folder,manifest

    def index(self, **kwargs):
        return ResumeIndex(self.parent,validate_artifacts=self.validator,**kwargs)

    def test_matching_new_record_uses_stat_without_full_source_hash(self):
        folder,_=self.history()
        fingerprint=Mock(side_effect=AssertionError('No full checksum needed'))
        hit=self.index().find(self.source,self.config,fingerprint=fingerprint)
        self.assertEqual(hit['folder'],str(folder.resolve()))
        self.assertEqual(hit['result']['localizations'],3)
        self.assertEqual(hit['source_stat'],source_identity(self.source))
        self.assertEqual(hit['resume_signature'],scientific_signature(self.config))
        fingerprint.assert_not_called()
        self.validator.assert_called_once()

    def test_same_filename_elsewhere_and_selected_scientific_changes_do_not_reuse(self):
        self.history()
        other=self.root/'another'/'input.csv'
        other.parent.mkdir()
        other.write_bytes(self.source.read_bytes())
        self.assertIsNone(self.index().find(other,self.config))
        variants=[]
        for key,value in (('formula','intensity>500'),('density',True)):
            changed=deepcopy(self.config);changed['postfit'][key]=value;variants.append(changed)
        changed=deepcopy(self.config);changed['input']['pixel_size_nm']=103.5;variants.append(changed)
        changed=deepcopy(self.config);changed['execution_engine']='A Python';variants.append(changed)
        changed=deepcopy(self.config);changed['modules']=['pre_drift_postfit','postfit'];variants.append(changed)
        changed=deepcopy(self.config);changed['unknown_scientific_option']=3;variants.append(changed)
        for config in variants:
            with self.subTest(config=config):
                self.assertIsNone(self.index().find(self.source,config))

    def test_signature_keeps_active_crop_skip_camera_drift_and_metrics(self):
        config=deepcopy(self.config)
        config['modules']=['localize','pre_drift_postfit','drift','morphology']
        config.update(raw_skip_frames=170,raw_crop={'left':25,'right':75,'top':25,'bottom':75},
                      localization={'camera_options':'offset=70 photons2adu=0.32',
                                    'analysis_options':'threshold=3.5*std(Wave.F1)'},
                      drift={'method':'meanshift','parameters':{'meanshift':{'nTimeBin':8}}},
                      morphology={'metrics':['AREA'],'threshold':.2})
        baseline=scientific_signature(config)
        changes=(('raw_skip_frames',0),('raw_crop',{'left':0,'right':100}),
                 ('localization',{'camera_options':'offset=100 photons2adu=1'}),
                 ('drift',{'method':'meanshift','parameters':{'meanshift':{'nTimeBin':4}}}),
                 ('morphology',{'metrics':['AREA','PERIMETER'],'threshold':.2}))
        for key,value in changes:
            changed=deepcopy(config);changed[key]=value
            self.assertNotEqual(scientific_signature(changed),baseline,key)

    def test_operational_and_provenance_changes_and_inactive_panels_are_ignored(self):
        self.history()
        changed=deepcopy(self.config)
        changed.update(output_dir='another-output',file_timeout_minutes=20,continue_on_error=True,
                       folder_skip_completed=False,camera_reference={'created_utc':'later','source_filename':'other'},
                       crop_applied={'working_tiff':'generated'},table_python='other-python',
                       local_b_provider_dir='other-provider-location',snapshot_written_utc='now',
                       render={'pixel_size_nm':200},morphology={'threshold':900},
                       drift={'method':'aim'},raw_skip_frames=123)
        hit=self.index().find(self.source,changed)
        self.assertIsNotNone(hit)
        # An active localization's executable/timeout location is operational.
        one=deepcopy(self.config);one['modules']=['localize']
        one['localization']={'camera_options':'offset=70','fiji_dir':'old','timeout_seconds':10}
        two=deepcopy(one);two['localization'].update(fiji_dir='new',python_executable='new-python',timeout_seconds=20)
        self.assertEqual(scientific_signature(one),scientific_signature(two))
        one['modules']=['drift'];one['drift']={'method':'meanshift','parameters':{'nTimeBin':8}}
        two=deepcopy(one);two['_run_dir']='temporary-result'
        two['drift'].update(_run_dir='temporary-author-run',_progress=lambda _payload:None,
                            official={'root':'local-author-copy','matlab_executable':'local-matlab','timeout_seconds':1})
        self.assertEqual(scientific_signature(one),scientific_signature(two))

    def test_incomplete_failed_or_malformed_history_and_invalid_artifacts_are_not_reused(self):
        for status in ('running','failed','timed_out','cancelled','skipped'):
            self.history(status=status,batch='morstorm-'+status)
        self.assertIsNone(self.index().find(self.source,self.config))
        folder,_=self.history(batch='morstorm-good')
        self.validator.return_value=False
        self.validator.side_effect=None
        self.assertIsNone(self.index().find(self.source,self.config))
        self.validator.side_effect=lambda *_args:True
        (folder/'stage-result.json').write_text('{')
        self.assertIsNone(self.index().find(self.source,self.config))
        (folder/'stage-result.json').unlink()
        self.assertIsNone(self.index().find(self.source,self.config))
        huge=10**1000
        save(folder/'stage-result.json',{'localizations':huge,'last_frame':5})
        record=json.loads((folder/'manifest.json').read_text());record['localizations']=huge
        save(folder/'manifest.json',record)
        self.assertIsNone(self.index().find(self.source,self.config))
        # An artifact validator is compulsory; no accidental existence-only skip.
        self.assertIsNone(ResumeIndex(self.parent).find(self.source,self.config))

    def test_changed_primary_input_does_not_reuse_and_legacy_requires_full_checksum(self):
        _,old=self.history(stat=False)
        fingerprint=Mock(side_effect=digest)
        hit=self.index().find(self.source,self.config,fingerprint=fingerprint)
        self.assertIsNotNone(hit)
        fingerprint.assert_called_once_with(self.source)
        self.assertEqual(hit['manifest']['input_sha256'],old['input_sha256'])
        self.assertIsNone(self.index().find(self.source,self.config))
        self.source.write_text(self.source.read_text()+'6,7,8\n')
        self.validator.side_effect=lambda *_args:True
        self.assertIsNone(self.index().find(self.source,self.config,fingerprint=digest))

    def test_yaml_is_part_of_source_identity_and_unrecorded_legacy_yaml_fails_closed(self):
        source=self.root/'input.hdf5'
        source.write_bytes(b'hdf-data-for-identity')
        yaml=source.with_suffix('.yaml');yaml.write_text('Frames: 10\nPixelsize: 100\n')
        cfg=deepcopy(self.config);cfg['input'].update(path=str(source),format='picasso')
        cfg['parameter_preset']='Picasso';cfg['postfit']={'link':True}
        self.history(source,cfg)
        self.validator.side_effect=lambda *_args:True
        self.assertIsNotNone(self.index().find(source,cfg))
        before=yaml.stat()
        yaml.write_text('Frames: 10\nPixelsize: 200\n')
        os.utime(yaml,ns=(before.st_atime_ns,before.st_mtime_ns))
        self.assertIsNone(self.index().find(source,cfg,fingerprint=digest))
        self.history(source,cfg,stat=False,batch='morstorm-legacy-hdf')
        checker=Mock(side_effect=digest)
        self.assertIsNone(self.index().find(source,cfg,fingerprint=checker))
        checker.assert_not_called()

    def test_alias_caches_legacy_proof_but_still_validates_original_result(self):
        original,old=self.history(stat=False)
        alias=self.parent/'morstorm-newer'/'001-input';alias.mkdir(parents=True)
        save(alias/'run-config.json',self.config)
        save(alias/'manifest.json',{**old,'status':'skipped_complete','reused_from':str(original),
                                    'source_stat':source_identity(self.source),
                                    'resume_artifacts':{'verified':'inventory-marker'}})
        stat=(original/'manifest.json').stat()
        os.utime(alias/'manifest.json',ns=(stat.st_atime_ns,stat.st_mtime_ns+1000000))
        checker=Mock(side_effect=AssertionError('Alias should avoid another legacy checksum'))
        hit=self.index().find(self.source,self.config,fingerprint=checker)
        self.assertEqual(hit['folder'],str(original.resolve()))
        self.assertEqual(hit['manifest']['resume_artifacts'],{'verified':'inventory-marker'})
        self.assertEqual(hit['manifest']['input_sha256'],old['input_sha256'])
        checker.assert_not_called()
        (original/'output.csv').unlink()
        self.assertIsNone(self.index().find(self.source,self.config,fingerprint=checker))

    def test_alias_outside_result_parent_and_current_batch_are_ignored(self):
        folder,old=self.history()
        self.assertIsNone(self.index(exclude_batch=folder.parent).find(self.source,self.config))
        alias=self.parent/'morstorm-alias'/'001-input';alias.mkdir(parents=True)
        save(alias/'run-config.json',self.config)
        save(alias/'manifest.json',{**old,'status':'skipped_complete','reused_from':str(self.root/'elsewhere')})
        (folder/'manifest.json').unlink()
        self.assertIsNone(self.index().find(self.source,self.config))

    def test_cancellation_propagates_and_source_is_restated_after_legacy_hash(self):
        self.history(stat=False)
        with self.assertRaises(ResumeCancelled):
            ResumeIndex(self.parent,cancelled=lambda:True)
        index=self.index()
        with self.assertRaises(ResumeCancelled):
            index.find(self.source,self.config,cancelled=lambda:True)
        calls=[]
        def changing_fingerprint(path):
            value=digest(path)
            path.write_text(path.read_text()+'6,7,8\n')
            calls.append(path)
            return value
        self.assertIsNone(index.find(self.source,self.config,fingerprint=changing_fingerprint))
        self.assertEqual(calls,[self.source])
        self.source.write_text('frame,x_nm,y_nm\n1,1,2\n3,3,4\n5,5,6\n')
        cancelled=[False]
        def cancelling_hash(path):
            value=digest(path);cancelled[0]=True;return value
        with self.assertRaises(ResumeCancelled):
            index.find(self.source,self.config,fingerprint=cancelling_hash,cancelled=lambda:cancelled[0])


if __name__=='__main__':
    unittest.main()
