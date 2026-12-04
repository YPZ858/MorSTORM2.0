from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import h5py
import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'gui'))
import input_quality
import table_stages
import worker


class StageOrder(unittest.TestCase):
    def pipeline(self, estimate):
        from morstorm_b.io import read_localizations, write_exports
        return SimpleNamespace(read_localizations=read_localizations, estimate=estimate, write_exports=write_exports)

    def config(self, root, modules, invalid_first=True):
        source = root/'source.csv'
        pd.DataFrame({'frame':[1,2,3], 'x_nm':[10.,11.,12.], 'y_nm':[20.,21.,22.],
                      'intensity [photon]':[0. if invalid_first else 10.,10.,10.],
                      'sigma [nm]':[100.,100.,100.],
                      'uncertainty [nm]':[np.nan if invalid_first else 1.,1.,1.]}).to_csv(source,index=False)
        config = {'input':{'path':str(source),'format':'csv','pixel_size_nm':100},
                  'output_dir':str(root),'modules':modules,'parameter_preset':'ThunderSTORM',
                  'drift':{'method':'meanshift','pixel_size_nm':100},
                  'pre_drift_postfit':{'formula':'intensity>0'},
                  'postfit':{'formula':'y<20.5'}}
        path = root/'config.json'
        path.write_text(json.dumps(config))
        return config,path

    def test_pre_cleanup_feeds_drift_and_post_cleanup_sees_corrected_coordinates(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            config,path=self.config(root,['pre_drift_postfit','drift','postfit'])
            calls=[]
            def estimate(table, settings):
                np.testing.assert_array_equal(table.frame,[1,2])
                np.testing.assert_array_equal(table.x_nm,[11.,12.])
                self.assertTrue((table['intensity [photon]']>0).all())
                settings['_progress']({'phase':'test','pairs':2})
                return np.array([[0.,0.],[1.,2.]]),{}
            pipeline=self.pipeline(estimate)
            def process(_pipeline, stage, source, settings, output):
                calls.append(stage)
                table=pipeline.read_localizations(source['path'],source).table
                if stage=='pre_drift_postfit':
                    self.assertEqual(settings[stage]['formula'],'intensity>0')
                    table=table[table['intensity [photon]']>0]
                    target=output/'pre-drift.csv'
                else:
                    self.assertEqual(Path(source['path']).name,'corrected.csv')
                    np.testing.assert_array_equal(table.frame,[2,3])
                    np.testing.assert_array_equal(table.y_nm,[21.,20.])
                    self.assertEqual(settings[stage]['formula'],'y<20.5')
                    table=table[table.y_nm<20.5]
                    target=output/'postfit.csv'
                table.to_csv(target,index=False)
                return {'path':str(target),'format':'csv','pixel_size_nm':100},{'output':target.name}
            stdout=StringIO()
            with patch.object(worker,'import_module',return_value=pipeline), patch.object(table_stages,'run',side_effect=process), redirect_stdout(stdout):
                worker.run('morstorm_b',path)
            self.assertEqual(calls,['pre_drift_postfit','postfit'])
            output=pd.read_csv(root/'postfit.csv')
            self.assertEqual(output.frame.tolist(),[3])
            self.assertEqual(output.y_nm.tolist(),[20.])
            np.testing.assert_array_equal(pd.read_csv(root/'drift.csv').frame,[2,3])
            self.assertIn('::morstorm-progress::',stdout.getvalue())
            self.assertNotIn('_progress',path.read_text())
            result=json.loads((root/'stage-result.json').read_text())
            self.assertEqual(result['drift']['original_frame_origin_1based'],2)
            self.assertEqual(result['fitting_quality']['rows'],2)
            self.assertEqual(json.loads((root/'fitting-quality.json').read_text())['status'],'passed')

    def test_invalid_fits_are_reported_before_estimate_without_row_changes(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            config,path=self.config(root,['drift'])
            before=Path(config['input']['path']).read_bytes()
            estimate=Mock()
            with patch.object(worker,'import_module',return_value=self.pipeline(estimate)):
                with self.assertRaises(input_quality.InvalidFits):
                    worker.run('morstorm_b',path)
            estimate.assert_not_called()
            self.assertEqual(Path(config['input']['path']).read_bytes(),before)
            self.assertEqual(json.loads((root/'fitting-quality.json').read_text())['invalid_rows'],1)
            self.assertFalse((root/'corrected.csv').exists())

    def test_legacy_postfit_only_remains_after_drift(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            config,path=self.config(root,['drift','postfit'],invalid_first=False)
            seen=[]
            def estimate(table,settings):
                np.testing.assert_array_equal(table.frame,[1,2,3])
                return np.zeros((3,2)),{}
            pipeline=self.pipeline(estimate)
            def process(_pipeline,stage,source,_config,output):
                seen.append((stage,Path(source['path']).name))
                table=pipeline.read_localizations(source['path'],source).table
                table.to_csv(output/'postfit.csv',index=False)
                return {'path':str(output/'postfit.csv'),'format':'csv','pixel_size_nm':100},{'output':'postfit.csv'}
            with patch.object(worker,'import_module',return_value=pipeline), patch.object(table_stages,'run',side_effect=process):
                worker.run('morstorm_b',path)
            self.assertEqual(seen,[('postfit','corrected.csv')])
            self.assertFalse((root/'pre-drift.csv').exists())

    def test_groups_use_independent_native_controls_and_distinct_files(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            cfg={'parameter_preset':'ThunderSTORM',
                 'pre_drift_postfit':{'formula':'intensity>0','density':True,'neighbors':4},
                 'postfit':{'formula':'uncertainty<30','merge':True,'merge_nm':15}}
            source={'path':str(root/'source.csv'),'pixel_size_nm':100}
            calls=[]
            def native(_pipeline,_source,_config,output,operations=(),reconstruction=False,prefix='postfit'):
                calls.append((prefix,operations))
                target=output/(prefix+'.csv')
                target.write_text(prefix)
                return {'path':str(target)},{'output':target.name,'input_rows':5,'output_rows':3,'operations':operations}
            with patch.object(table_stages,'thunderstorm',side_effect=native):
                table_stages.run(None,'pre_drift_postfit',source,cfg,root)
                before=(root/'pre-drift.csv').read_bytes()
                table_stages.run(None,'postfit',source,cfg,root)
            self.assertEqual((root/'pre-drift.csv').read_bytes(),before)
            self.assertEqual(calls[0][0],'pre-drift')
            self.assertTrue(any('action=density' in op for op in calls[0][1]))
            self.assertFalse(any('action=merge' in op for op in calls[0][1]))
            self.assertEqual(calls[1][0],'postfit')
            self.assertTrue(any('action=merge' in op for op in calls[1][1]))
            for prefix in ('pre-drift','postfit'):
                for suffix in ('source.json','settings.json','statistics.json','processing.log'):
                    self.assertTrue((root/f'{prefix}-{suffix}').is_file())
            self.assertEqual(table_stages.stage_prefix('reconstruct'),'reconstruct')

    def test_picasso_groups_keep_independent_filters_link_and_hdf5_outputs(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            path=root/'source.hdf5'
            data=np.array([(i,float(i),float(i),p,.01,.01) for i,p in enumerate((5,15,25,35))],
                          dtype=[('frame','u4'),('x','f4'),('y','f4'),('photons','f4'),('lpx','f4'),('lpy','f4')])
            with h5py.File(path,'w') as output:
                output['locs']=data
            path.with_suffix('.yaml').write_text(yaml.safe_dump({'Frames':4}))
            def load_locs(name):
                with h5py.File(name) as source:
                    rows=source['locs'][:].view(np.recarray)
                return rows,list(yaml.safe_load_all(Path(name).with_suffix('.yaml').read_text()))
            def save_info(name,info):
                Path(name).write_text(yaml.safe_dump_all(info))
            link=Mock(side_effect=lambda rows,*args,**kwargs:rows)
            fake=ModuleType('picasso')
            fake.io=SimpleNamespace(load_locs=load_locs,save_info=save_info)
            fake.postprocess=SimpleNamespace(link=link)
            config={'parameter_preset':'Picasso','pre_drift_postfit':{'min_photons':10,'link':True,'link_nm':20,'dark_frames':2},
                    'postfit':{'min_photons':20,'link':False}}
            with patch.dict(sys.modules,{'picasso':fake}):
                pre,meta=table_stages.run(None,'pre_drift_postfit',{'path':str(path),'pixel_size_nm':100},config,root)
                before=(root/'pre-drift.hdf5').read_bytes()
                post,after=table_stages.run(None,'postfit',pre,config,root)
            self.assertEqual((meta['output_rows'],after['output_rows']),(3,2))
            self.assertEqual((root/'pre-drift.hdf5').read_bytes(),before)
            self.assertEqual(Path(post['path']).name,'postfit.hdf5')
            self.assertEqual(link.call_count,1)
            self.assertEqual(link.call_args.kwargs['r_max'],.2)
            self.assertEqual(link.call_args.kwargs['max_dark_time'],2)
            self.assertTrue((root/'pre-drift.yaml').is_file())
            self.assertTrue((root/'postfit.yaml').is_file())

    def test_quality_cli_writes_passed_and_invalid_reports(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            source,report=root/'locs.csv',root/'quality.json'
            for value,code in ((10.,0),(0.,2)):
                pd.DataFrame({'photons':[value]}).to_csv(source,index=False)
                with redirect_stdout(StringIO()),redirect_stderr(StringIO()):
                    self.assertEqual(input_quality.main([str(source),'--report',str(report)]),code)
                self.assertEqual(json.loads(report.read_text())['invalid_rows'],int(code==2))

    @unittest.skipUnless(os.environ.get('MORSTORM_FIJI'),'Set MORSTORM_FIJI for native table-stage integration')
    def test_native_thunderstorm_pre_filter_and_post_merge_keep_separate_tables(self):
        import morstorm_b.pipeline as pipeline
        with TemporaryDirectory() as directory:
            root=Path(directory)
            source=root/'source.csv'
            pd.DataFrame({'frame':[1,2,3,3],'x [nm]':[1000.,1000.,1000.,5000.],
                          'y [nm]':[1000.,1000.,1000.,5000.],'sigma [nm]':[100.]*4,
                          'intensity [photon]':[0.,100.,100.,100.],
                          'bkgstd [photon]':[1.]*4,'uncertainty [nm]':[np.nan,1.,1.,1.]}).to_csv(source,index=False)
            config={'parameter_preset':'ThunderSTORM','modules':['pre_drift_postfit','postfit'],
                    'morphology':{'fiji_dir':os.environ['MORSTORM_FIJI']},
                    'pre_drift_postfit':{'formula':'intensity>0'},'postfit':{'merge':True,'merge_nm':20}}
            pre,meta=table_stages.run(pipeline,'pre_drift_postfit',{'path':str(source),'format':'thunderstorm','pixel_size_nm':100},config,root)
            before=Path(pre['path']).read_bytes()
            post,merged=table_stages.run(pipeline,'postfit',pre,config,root)
            self.assertEqual((meta['output_rows'],merged['output_rows']),(3,2))
            self.assertEqual(Path(pre['path']).read_bytes(),before)
            self.assertTrue((root/'pre-drift-settings.log').is_file())
            self.assertTrue((root/'postfit-settings.log').is_file())
            self.assertEqual(input_quality.check_file(post['path'])['invalid_rows'],0)


if __name__=='__main__':
    unittest.main()
