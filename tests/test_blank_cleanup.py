"""Empty optional cleanup groups preserve the complete localization input."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import h5py
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'gui'))
import table_stages
from morstorm_b.io import read_localizations


class BlankCleanup(unittest.TestCase):
    def assert_records(self, root, stage, count):
        prefix=table_stages.stage_prefix(stage)
        for suffix in ('source.json','settings.json','statistics.json','processing.log'):
            self.assertTrue((root/f'{prefix}-{suffix}').is_file())
        statistics=json.loads((root/f'{prefix}-statistics.json').read_text(encoding='utf-8'))
        self.assertEqual(statistics['status'],'no_op')
        self.assertEqual(statistics['reason'],'No cleanup operations enabled')
        self.assertEqual(statistics['operations'],[])
        self.assertEqual((statistics['input_rows'],statistics['output_rows']),(count,count))
        self.assertIn('No operations enabled; input copied unchanged',
                      (root/f'{prefix}-processing.log').read_text(encoding='utf-8'))

    def test_both_thunderstorm_groups_copy_csv_bytes_and_preserve_source_descriptor(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            source_file=root/'source.csv'
            data=('t,xc,yc,intensity [photon],custom note\r\n'
                  '2,1.123456789012345,-2.987654321098765,0,"keep, original"\r\n'
                  '0,-3.5,4.75,12,extra\r\n').encode('utf-8')
            source_file.write_bytes(data)
            source={'path':str(source_file),'format':'csv','coordinate_unit':'pixel',
                    'frame_base':0,'pixel_size_nm':103.5,
                    'columns':{'frame':'t','x_nm':'xc','y_nm':'yc'},
                    'coordinate_offset_nm':[12.,-7.],'custom_metadata':{'keep':True}}
            original=deepcopy(source)
            pipeline=SimpleNamespace(read_localizations=read_localizations)
            expected=read_localizations(source_file,source).table
            for stage in ('pre_drift_postfit','postfit'):
                for formula in (None,'',' \t '):
                    with self.subTest(stage=stage,formula=formula):
                        config={'parameter_preset':'ThunderSTORM',stage:{'formula':formula}}
                        with patch.object(table_stages,'thunderstorm',side_effect=AssertionError('Native engine must not launch')), \
                                patch.object(table_stages,'picasso',side_effect=AssertionError('Picasso must not import')):
                            updated,metadata=table_stages.run(pipeline,stage,source,config,root)
                        target=root/(table_stages.stage_prefix(stage)+'.csv')
                        self.assertEqual(target.read_bytes(),data)
                        self.assertEqual(source_file.read_bytes(),data)
                        self.assertEqual(source,original)
                        self.assertEqual({**updated,'path':source['path']},source)
                        self.assertEqual(Path(updated['path']),target)
                        pd.testing.assert_frame_equal(read_localizations(target,updated).table,expected)
                        self.assertEqual(metadata['input_rows'],2)
                        self.assert_records(root,stage,2)

    def test_both_picasso_groups_preserve_hdf_bytes_sidecar_extra_data_and_attributes(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            path=root/'original.h5'
            rows=np.array([(2,1.125,-4.5,0.),(0,-3.,7.25,12.)],
                          dtype=[('frame','u4'),('x','f8'),('y','f8'),('photons','f8')])
            with h5py.File(path,'w') as handle:
                handle.create_dataset('locs',data=rows)
                handle.create_dataset('custom-records',data=[41,42])
                handle.attrs['instrument-note']='retain this attribute'
            yaml=b'Frames: 3\r\nPixelsize: 103.5\r\n---\r\nCustom: original metadata\r\n'
            path.with_suffix('.yaml').write_bytes(yaml)
            data=path.read_bytes()
            source={'path':str(path),'format':'picasso','pixel_size_nm':103.5,
                    'coordinate_offset_nm':[13.,-7.],'custom_metadata':{'value':'preserved'}}
            original=deepcopy(source)
            pipeline=SimpleNamespace(read_localizations=read_localizations)
            expected=read_localizations(path,source).table
            for stage in ('pre_drift_postfit','postfit'):
                with self.subTest(stage=stage):
                    config={'parameter_preset':'Picasso',stage:{'link':False,'min_photons':None,'max_precision_nm':None}}
                    with patch.object(table_stages,'picasso',side_effect=AssertionError('Picasso must not import')), \
                            patch.object(table_stages,'thunderstorm',side_effect=AssertionError('Fiji must not launch')):
                        updated,metadata=table_stages.run(pipeline,stage,source,config,root)
                    target=root/(table_stages.stage_prefix(stage)+'.hdf5')
                    self.assertEqual(Path(updated['path']),target)
                    self.assertEqual(target.read_bytes(),data)
                    self.assertEqual(target.with_suffix('.yaml').read_bytes(),yaml)
                    self.assertEqual(path.read_bytes(),data)
                    self.assertEqual(path.with_suffix('.yaml').read_bytes(),yaml)
                    self.assertEqual(source,original)
                    self.assertEqual({**updated,'path':source['path']},source)
                    pd.testing.assert_frame_equal(read_localizations(target,updated).table,expected)
                    self.assertEqual(metadata['output_rows'],2)
                    self.assert_records(root,stage,2)

    def test_blank_formula_keeps_each_selected_native_operation_active(self):
        for stage in ('pre_drift_postfit','postfit'):
            for selected,operation in (('duplicates','action=duplicates'),('density','action=density'),('merge','action=merge')):
                with self.subTest(stage=stage,operation=operation),TemporaryDirectory() as directory:
                    root=Path(directory)
                    config={'parameter_preset':'ThunderSTORM',stage:{'formula':' \t ',selected:True}}
                    native=Mock(return_value=({'path':'native.csv'},
                                             {'output':'native.csv','input_rows':3,'output_rows':2,'operations':[operation]}))
                    with patch.object(table_stages,'thunderstorm',native):
                        _,metadata=table_stages.run(None,stage,{'path':'source.csv'},config,root)
                    self.assertFalse(table_stages.cleanup_is_noop(config,stage))
                    sent=native.call_args.args[4]
                    self.assertEqual(len(sent),1)
                    self.assertTrue(sent[0].startswith(operation),sent)
                    self.assertNotIn('action=filter',sent[0])
                    self.assertEqual(metadata['output_rows'],2)

    def test_picasso_zero_photon_bound_and_meaningful_ts_formula_are_not_noops(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            native=Mock(return_value=({'path':'filtered.hdf5'},
                                     {'output':'filtered.hdf5','input_rows':3,'output_rows':2,'operations':{'min_photons':0}}))
            for stage in ('pre_drift_postfit','postfit'):
                config={'parameter_preset':'Picasso',stage:{'min_photons':0,'link':False}}
                self.assertFalse(table_stages.cleanup_is_noop(config,stage))
                with patch.object(table_stages,'picasso',native):
                    table_stages.run(None,stage,{'path':'source.hdf5'},config,root)
                self.assertEqual(native.call_args.kwargs['section'],stage)
                self.assertEqual(native.call_args.args[2][stage]['min_photons'],0)
                for formula in ('0','intensity',' intensity > 0 '):
                    self.assertFalse(table_stages.cleanup_is_noop({'parameter_preset':'ThunderSTORM',stage:{'formula':formula}},stage))
            for formula in (0,False,1,[]):
                with self.assertRaisesRegex(ValueError,'must be text'):
                    table_stages.cleanup_is_noop({'parameter_preset':'ThunderSTORM','postfit':{'formula':formula}},'postfit')

    def test_empty_sections_default_to_noop_and_invalid_inputs_still_fail(self):
        for backend in ('ThunderSTORM','Picasso'):
            for stage in ('pre_drift_postfit','postfit'):
                self.assertTrue(table_stages.cleanup_is_noop({'parameter_preset':backend},stage))
        with TemporaryDirectory() as directory:
            root=Path(directory)
            pipeline=SimpleNamespace(read_localizations=Mock())
            for backend,suffix in (('ThunderSTORM','.hdf5'),('Picasso','.csv')):
                with self.subTest(backend=backend),self.assertRaisesRegex(ValueError,'matching localization table'):
                    table_stages.run(pipeline,'postfit',{'path':str(root/('bad'+suffix))},
                                     {'parameter_preset':backend},root)
            with self.assertRaisesRegex(ValueError,'matching YAML'):
                table_stages.run(pipeline,'postfit',{'path':str(root/'no-sidecar.hdf5')},
                                 {'parameter_preset':'Picasso'},root)
            pipeline.read_localizations.assert_not_called()

    def test_input_already_at_output_path_does_not_copy_onto_itself(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            path=root/'pre-drift.csv'
            data=b'frame,x_nm,y_nm,extra\n1,3,4,retained\n'
            path.write_bytes(data)
            source={'path':str(path),'format':'csv'}
            pipeline=SimpleNamespace(read_localizations=read_localizations)
            updated,metadata=table_stages.run(pipeline,'pre_drift_postfit',source,
                                             {'parameter_preset':'ThunderSTORM'},root)
            self.assertEqual(updated['path'],str(path))
            self.assertEqual(path.read_bytes(),data)
            self.assertEqual(metadata['output_rows'],1)


if __name__=='__main__':
    unittest.main()
