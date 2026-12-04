from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import json
import os

import h5py
import numpy as np
import tifffile
import yaml
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'gui'))
import parameters
import raw_crop
import runner
import thunderstorm_options as ts
import worker


class InputSelection(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('MORSTORM_FIJI'),'Set MORSTORM_FIJI for native scoped-filter validation')
    def test_native_filter_width_is_independent_of_initial_fit_width(self):
        from morstorm_b.localize import localize
        with TemporaryDirectory() as directory:
            folder=Path(directory)
            yy,xx=np.mgrid[:32,:32]
            signal=15+400*np.exp(-((xx-15.3)**2+(yy-15.7)**2)/(2*1.3**2))
            movie=(100+np.random.default_rng(51).poisson(signal,size=(4,32,32))).astype(np.uint16)
            source=folder/'raw.tif'
            tifffile.imwrite(source,movie,photometric='minisblack',metadata={'axes':'TYX'})
            profile=runner.load_profile('raw','ThunderSTORM','meanshift')
            fields=parameters.values(profile.config,'ThunderSTORM')
            fields.update(filter='Gaussian filter',filterwidth=2.1,sigma=1.1,threshold='std(Gauss.F)')
            parameters.set_values(profile.config,'ThunderSTORM',fields)
            settings=profile.config['localization'].copy()
            settings.update(input=str(source),output=str(folder/'locs.csv'),fiji_dir=os.environ['MORSTORM_FIJI'])
            localize(settings)
            text=(folder/'locs-protocol.txt').read_text()
            objects=[]
            while '{' in text:
                text=text[text.index('{'):]
                obj,end=json.JSONDecoder().raw_decode(text)
                objects.append(obj);text=text[end:]
            selected={obj.get('name'):obj for obj in objects}
            filter_width=selected['Gaussian filter']['parameters']['trackedParameters']['sigma']['value']
            fit_width=selected['PSF: Integrated Gaussian']['parameters']['trackedParameters']['sigma']['value']
            self.assertEqual((filter_width,fit_width),(2.1,1.1))

    def test_drift_uses_retained_localization_origin_and_exports_original_frames(self):
        from morstorm_b.io import Localizations, write_exports
        source=pd.DataFrame({'frame':[8,10],'x_nm':[100.,200.],'y_nm':[300.,400.]})
        locs=Localizations(source.copy(),{'format':'thunderstorm'})
        def estimate(table,config):
            np.testing.assert_array_equal(table.frame,[1,3])
            return np.array([[0.,0.],[1.,2.],[3.,4.]]),{}
        pipeline=SimpleNamespace(read_localizations=lambda *_:locs,estimate=estimate,write_exports=write_exports)
        with TemporaryDirectory() as directory:
            root=Path(directory)
            config={'output_dir':str(root),'input':{'path':'unused.csv'},'modules':['drift'],
                    'drift':{'pixel_size_nm':100},'raw_skip_frames':6}
            runner.save_json(root/'config.json',config)
            with patch.object(worker,'import_module',return_value=pipeline):
                worker.run('morstorm_b',root/'config.json')
            corrected=pd.read_csv(root/'corrected.csv')
            np.testing.assert_array_equal(corrected.frame,[8,10])
            np.testing.assert_array_equal(corrected.x_nm,[100,197])
            np.testing.assert_array_equal(pd.read_csv(root/'drift.csv').frame,[8,9,10])
            np.testing.assert_array_equal(source.frame,[8,10])

    def test_trim_crop_and_both_localization_frame_conventions(self):
        with TemporaryDirectory() as directory:
            folder=Path(directory)
            movie=np.arange(10*12*16,dtype=np.uint16).reshape(10,12,16)
            source,target=folder/'source.tif',folder/'prepared.tif'
            tifffile.imwrite(source,movie,photometric='minisblack',compression='deflate',metadata={'axes':'TYX'})
            applied=raw_crop.crop_tiff(source,target,{'left':25,'top':25,'right':75,'bottom':75},lambda:False,100,3)
            np.testing.assert_array_equal(tifffile.imread(target),movie[3:,3:9,4:12])
            np.testing.assert_array_equal(tifffile.imread(source),movie)
            self.assertEqual(applied['first_original_frame_1based'],4)
            self.assertEqual(applied['frames'],7)
            csv=folder/'locs.csv'
            csv.write_text('frame,x [nm],y [nm]\n1,10,20\n7,30,40\n',encoding='utf-8')
            raw_crop.restore_localizations(csv,applied)
            self.assertEqual(csv.read_text().splitlines()[1:],['4.0,410.0,320.0','10.0,430.0,340.0'])
            hdf=folder/'locs.hdf5'
            records=np.array([(0,1.,2.),(6,3.,4.)],dtype=[('frame','u4'),('x','f4'),('y','f4')])
            with h5py.File(hdf,'w') as output:
                output['locs']=records
            hdf.with_suffix('.yaml').write_text(yaml.safe_dump({'Frames':7,'Height':6,'Width':8}))
            raw_crop.restore_localizations(hdf,applied)
            with h5py.File(hdf) as output:
                np.testing.assert_array_equal(output['locs']['frame'],[3,9])
                np.testing.assert_array_equal(output['locs']['x'],[5,7])
            info=yaml.safe_load(hdf.with_suffix('.yaml').read_text())
            self.assertEqual((info['Frames'],info['Height'],info['Width']),(10,12,16))
            with self.assertRaisesRegex(ValueError,'no input frames'):
                raw_crop.crop_tiff(source,folder/'empty.tif',None,lambda:False,100,10)
            self.assertFalse((folder/'empty.partial').exists())

    def test_menu_switches_and_trim_roundtrip_for_all_engines(self):
        profile=runner.load_profile('raw','ThunderSTORM','meanshift')
        values=parameters.values(profile.config,'ThunderSTORM')
        values.update(filter='Gaussian filter',filterwidth=2.1,sigma=1.1,
                      detector='Non-maximum suppression',radius=4,threshold='2*std(Gauss.F)')
        parameters.set_values(profile.config,'ThunderSTORM',values)
        opts=parameters.macro_options(profile.config['localization']['analysis_options'])
        self.assertEqual((opts['filterwidth'],opts['sigma'],opts['radius']),('2.1','1.1','4'))
        self.assertNotIn('scale',opts)
        self.assertNotIn('connectivity',opts)
        profile.config['raw_skip_frames']=6
        with TemporaryDirectory() as directory:
            preset=Path(directory)/'preset.json'
            runner.save_json(preset,parameters.export_preset(profile,('localize','drift'),100,8,10))
            restored,modules=parameters.import_preset(preset,'Picasso')
            for engine in runner.ENGINES:
                job=runner.make_job(restored,engine,'source.tif',False,modules,directory,100,8,None,10)
                self.assertEqual(job.config['raw_skip_frames'],6)
                self.assertEqual(parameters.macro_options(job.config['localization']['analysis_options']),opts)
        values=parameters.values(profile.config,'ThunderSTORM')
        values['filter']='made-up filter'
        with self.assertRaisesRegex(ValueError,'choose'):
            parameters.set_values(profile.config,'ThunderSTORM',values)
        for bad in (-1,1.2,float('nan'),True,'abc'):
            with self.assertRaises(ValueError):
                raw_crop.validate_skip(bad)

    def test_each_native_menu_has_only_its_selected_parameters(self):
        for name,defaults in ts.FILTERS.items():
            profile=runner.load_profile('raw','ThunderSTORM','meanshift')
            values=parameters.values(profile.config,'ThunderSTORM')
            values.update(filter=name,**defaults)
            parameters.set_values(profile.config,'ThunderSTORM',values)
            actual=parameters.macro_options(profile.config['localization']['analysis_options'])
            self.assertEqual(actual['filter'],name)
            for key in set().union(*(set(v) for v in ts.FILTERS.values())):
                self.assertEqual(key in actual,key in defaults,(name,key))


if __name__=='__main__':
    unittest.main()
