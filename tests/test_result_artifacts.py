from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import h5py
import numpy as np
import tifffile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'gui'))
import result_artifacts as artifacts


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class ResultArtifacts(unittest.TestCase):
    def fixture(self, root, modules=('pre_drift_postfit', 'postfit'), *, picasso=False, objects=1, metrics=None):
        config = {'modules':list(modules), 'parameter_preset':'Picasso' if picasso else 'ThunderSTORM',
                  'input':{'path':str(root/('input.hdf5' if picasso else 'input.csv')),
                           'format':'picasso' if picasso else 'csv'},
                  'morphology':{'metrics':['AREA'] if metrics is None else metrics}}
        result = {'localizations':2, 'last_frame':2}
        if 'localize' in modules:
            result['localization']={'output':'localized.hdf5' if picasso else 'localized.csv',
                                    'backend':'picasso' if picasso else 'thunderstorm'}
        for stage,prefix in (('pre_drift_postfit','pre-drift'),('postfit','postfit')):
            if stage in modules:
                config[stage]={}
                result[stage]={'output':prefix+('.hdf5' if picasso else '.csv'),
                               'input_rows':2,'output_rows':2,'status':'no_op','operations':[]}
        if 'drift' in modules:
            result['drift']={'method':'meanshift'}
        if 'reconstruct' in modules:
            result['reconstruct']={'output':'thunderstorm-reconstruction.tif',
                                   'pixel_size_nm':10,'origin_nm':[0,0],
                                   'localization_table':'reconstruction-localizations.csv'}
        if 'morphology' in modules:
            result['render']={'pixel_size_nm':10,'origin_nm':[0,0],'shape_yx':[2,2]}
            result['morphology']={'metrics':config['morphology']['metrics']}
        jsons={'run-config.json':config,'stage-result.json':result,'parameters.json':config,
               'parameters-preset.json':config,'fitting-quality.json':{'status':'passed','rows':2},
               'render.json':result.get('render',{}),'reconstruction.json':result.get('reconstruct',{}),
               'object-map.json':{'objects':objects,'assigned_localizations':2 if objects else 0,
                                  'unassigned_localizations':0 if objects else 2},
               'measurement-columns.json':{'metrics':[{'key':key,'columns':{'AREA':'Area','PERIMETER':'Perimeter'}[key]}
                                                     for key in config['morphology']['metrics']]}}
        for stage,prefix in (('pre_drift_postfit','pre-drift'),('postfit','postfit')):
            if stage in modules:
                jsons[prefix+'-source.json']={'path':config['input']['path'],'pixel_size_nm':100}
                jsons[prefix+'-settings.json']=config[stage]
                jsons[prefix+'-statistics.json']={'stage':stage,**result[stage]}
        tables={
            'drift.csv':'frame,dx_nm,dy_nm\n1,0,0\n2,1,1\n',
            'corrected.csv':'frame,x_nm,y_nm\n1,10,20\n2,11,21\n',
            'thunderstorm.csv':'frame,x [nm],y [nm]\n1,10,20\n2,11,21\n',
            'coordinates.csv':'x_nm,y_nm\n10,20\n11,21\n',
            'quantification-localizations.csv':'frame,x_nm,y_nm,note\n1,10,20,"line one\nline two"\n2,11,21,last',
            'assignments.csv':'row_id,label\n1,1\n2,1\n',
            'localization-objects.csv':'row_id,ObjectLabel,label_col,label_row,x_nm,y_nm\n1,1,0,0,10,20\n2,1,0,0,11,21\n',
            'reconstruction-localizations.csv':'ReconstructionRowID,ReconstructionCol,ReconstructionRow\n1,0,0\n2,1,1\n',
            'morphology.csv':','.join([{'AREA':'Area','PERIMETER':'Perimeter'}[key] for key in config['morphology']['metrics']]
                                     +['ObjectLabel','LocalizationCount'])+'\n'
                             +(','.join(['1']*len(config['morphology']['metrics'])+['1','2'])+'\n' if objects else ''),
        }
        for name in artifacts.expected_artifacts(config,result):
            path=root/name
            if path.suffix=='.json':
                path.write_text(json.dumps(jsons.get(name,{})),encoding='utf-8')
            elif path.suffix=='.csv':
                # No-op input tables may use custom source descriptor columns.
                path.write_text(tables.get(name,'t,xc,yc,note\n0,1,2,"a\nb"\n1,3,4,last'),encoding='utf-8')
            elif path.suffix=='.tif':
                tifffile.imwrite(path,np.zeros((2,2),dtype=np.float32),metadata=None)
            elif path.suffix=='.hdf5':
                records=np.zeros(2,dtype=[('frame','i4'),('x','f4'),('y','f4')])
                records['frame']=[0,1]
                with h5py.File(path,'w') as handle:
                    handle.create_dataset('locs',data=records)
            elif path.suffix=='.yaml':
                path.write_text('Frames: 2\nPixelsize: 100\n',encoding='utf-8')
            else:
                path.write_text('completed output\n',encoding='utf-8')
        return config,result

    def test_complete_csv_hdf5_and_all_stage_inventories(self):
        all_stages=('localize','pre_drift_postfit','drift','postfit','reconstruct','morphology')
        for picasso in (False,True):
            with self.subTest(picasso=picasso),TemporaryDirectory() as directory:
                root=Path(directory)
                config,result=self.fixture(root,all_stages,picasso=picasso)
                record=artifacts.completion_record(root,config,result)
                names=artifacts.expected_artifacts(config,result)
                self.assertEqual(set(record['resume_artifacts']),set(names))
                self.assertNotIn('manifest.json',names)
                self.assertNotIn('raw-cropped.tif',names)
                self.assertTrue(artifacts.validate_artifacts(root,config,result,record))
                with patch.object(artifacts,'_digest',side_effect=AssertionError('unchanged artifacts should not be rehashed')):
                    self.assertTrue(artifacts.validate_artifacts(root,config,result,record))

    def test_drift_exports_follow_actual_table_format_not_audit_preset(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            config,result=self.fixture(root,('drift',))
            config['parameter_preset']='Picasso'
            self.assertNotIn('picasso_corrected.hdf5',artifacts.expected_artifacts(config,result))
            self.assertTrue(artifacts.validate_artifacts(root,config,result,{}))
            config['input'].update(format='auto',path='input.h5')
            self.assertIn('picasso_corrected.hdf5',artifacts.expected_artifacts(config,result))
            for stage in ('localize','pre_drift_postfit'):
                cfg={**config,'modules':[stage,'drift']}
                key='localization' if stage=='localize' else stage
                for suffix,expected in (('.csv',False),('.hdf5',True)):
                    out={**result,key:{'output':'input'+suffix}}
                    self.assertEqual('picasso_corrected.hdf5' in artifacts.expected_artifacts(cfg,out),expected)

    def test_empty_object_and_counts_only_outputs_are_valid(self):
        for metrics in ([],['AREA']):
            with self.subTest(metrics=metrics),TemporaryDirectory() as directory:
                root=Path(directory)
                config,result=self.fixture(root,('morphology',),objects=0,metrics=metrics)
                self.assertTrue(artifacts.validate_artifacts(root,config,result,{}))
                self.assertTrue(artifacts.completion_record(root,config,result)['resume_artifacts'])
                if metrics:
                    measurement=root/'measurement-columns.json'
                    measurement.write_text(json.dumps({'metrics':{'key':'AREA','columns':'Area'}}))
                    self.assertTrue(artifacts.validate_artifacts(root,config,result,{}))
                    config['morphology']['metrics']=['PERIMETER']
                    self.assertFalse(artifacts.validate_artifacts(root,config,result,{}))

    def test_missing_empty_or_malformed_artifacts_fail_closed(self):
        cases=('missing','empty','json','tiff','hdf5','yaml','header','stats','quality')
        modules=('localize','pre_drift_postfit','drift','morphology')
        for case in cases:
            with self.subTest(case=case),TemporaryDirectory() as directory:
                root=Path(directory)
                config,result=self.fixture(root,modules,picasso=True)
                if case=='missing':(root/'parameters.md').unlink()
                elif case=='empty':(root/'parameters.md').write_bytes(b'')
                elif case=='json':(root/'stage-result.json').write_text('{')
                elif case=='tiff':
                    path=root/'labels.tif';path.write_bytes(path.read_bytes()[:-1])
                elif case=='hdf5':
                    path=root/'localized.hdf5';path.write_bytes(path.read_bytes()[:128])
                elif case=='yaml':(root/'localized.yaml').write_text('Frames: [\n')
                elif case=='header':(root/'assignments.csv').write_text('wrong\n1\n')
                elif case=='stats':(root/'pre-drift-statistics.json').write_text('{}')
                else:(root/'fitting-quality.json').write_text('{"status":"invalid_fits"}')
                self.assertFalse(artifacts.validate_artifacts(root,config,result,{}))

    def test_inventory_detects_modification_and_allows_same_bytes_after_touch(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            config,result=self.fixture(root)
            record=artifacts.completion_record(root,config,result)
            target=root/'postfit.csv'
            entry=record['resume_artifacts'][target.name]
            os.utime(target,ns=(target.stat().st_atime_ns,entry['mtime_ns']+1000000000))
            fingerprint=Mock(side_effect=digest)
            self.assertTrue(artifacts.validate_artifacts(root,config,result,record,fingerprint=fingerprint))
            fingerprint.assert_called_once_with(target)
            data=target.read_bytes()
            target.write_bytes(data.replace(b'last',b'next'))
            os.utime(target,ns=(target.stat().st_atime_ns,entry['mtime_ns']+2000000000))
            self.assertEqual(target.stat().st_size,entry['size_bytes'])
            self.assertFalse(artifacts.validate_artifacts(root,config,result,record))

    def test_incomplete_or_invalid_inventory_does_not_fall_back_to_legacy(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            config,result=self.fixture(root)
            good=artifacts.completion_record(root,config,result)
            for bad in ({},None,[],{'postfit.csv':{'size_bytes':1}}):
                record={'resume_artifacts':bad}
                self.assertFalse(artifacts.validate_artifacts(root,config,result,record))
            modified=deepcopy(good)
            modified['resume_artifacts']['postfit.csv']['sha256']='bad'
            self.assertFalse(artifacts.validate_artifacts(root,config,result,modified))

    def test_external_paths_and_symlinks_cannot_establish_completion(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            config,result=self.fixture(root)
            for unsafe in ('../elsewhere.csv','/elsewhere.csv','C:/elsewhere.csv','..\\elsewhere.csv'):
                candidate=deepcopy(result)
                candidate['postfit']['output']=unsafe
                self.assertFalse(artifacts.validate_artifacts(root,config,candidate,{}))
            with patch.object(Path,'is_symlink',return_value=True):
                self.assertFalse(artifacts.validate_artifacts(root,config,result,{}))

    def test_callback_cancellation_and_inventory_capture_races_are_not_ignored(self):
        class Cancelled(Exception):pass
        with TemporaryDirectory() as directory:
            root=Path(directory)
            config,result=self.fixture(root)
            good=artifacts.completion_record(root,config,result)
            target=root/'postfit.csv'
            os.utime(target,ns=(target.stat().st_atime_ns,target.stat().st_mtime_ns+1000000000))
            with self.assertRaises(Cancelled):
                artifacts.validate_artifacts(root,config,result,good,fingerprint=Mock(side_effect=Cancelled()))
            def mutate(path):
                result=digest(path)
                path.write_bytes(path.read_bytes()+b'changed')
                return result
            with self.assertRaisesRegex(ValueError,'changed'):
                artifacts.completion_record(root,config,result,fingerprint=mutate)


if __name__=='__main__':
    unittest.main()
