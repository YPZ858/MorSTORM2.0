from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'gui'))
import parameters
import runner
from run_records import save_parameters


class CleanupPresets(unittest.TestCase):
    def test_independent_groups_and_timeout_roundtrip_for_both_backends_and_engines(self):
        stages=('pre_drift_postfit','drift','postfit','morphology')
        for backend in runner.BACKENDS:
            profile=runner.load_profile('cached',backend,'meanshift')
            pre=parameters.values(profile.config,f'{backend} pre-drift')
            post=parameters.values(profile.config,f'{backend} postfit')
            if backend=='ThunderSTORM':
                pre.update(formula='intensity>0',density=True,neighbors=4)
                post.update(merge=True,merge_nm=25)
            else:
                pre.update(min_photons=100,max_precision_nm=30)
                post.update(link=True,link_nm=25)
            parameters.set_values(profile.config,f'{backend} pre-drift',pre)
            parameters.set_values(profile.config,f'{backend} postfit',post)
            pre=parameters.values(profile.config,f'{backend} pre-drift')
            post=parameters.values(profile.config,f'{backend} postfit')
            profile.config['file_timeout_minutes']=2.5
            profile.config['continue_on_error']=True
            with TemporaryDirectory() as directory:
                root=Path(directory)
                source=root/('input.hdf5' if backend=='Picasso' else 'input.csv')
                if backend=='ThunderSTORM':
                    source.write_text('frame,x [nm],y [nm]\n1,0,0\n')
                for engine in runner.ENGINES:
                    job=runner.make_job(profile,engine,str(source),False,stages,directory,103.5,8,None,10)
                    config=runner.file_config(job,source,root)
                    save_parameters(root,config)
                    imported,selected=parameters.import_preset(root/'parameters-preset.json',backend)
                    self.assertEqual(selected,stages)
                    self.assertEqual(imported.config['file_timeout_minutes'],2.5)
                    self.assertIs(imported.config['continue_on_error'],True)
                    self.assertEqual(parameters.values(imported.config,f'{backend} pre-drift'),pre)
                    self.assertEqual(parameters.values(imported.config,f'{backend} postfit'),post)
                    saved=json.loads((root/'parameters.json').read_text())
                    self.assertEqual(saved['parameter_details'][f'{backend} pre-drift'],pre)
                    self.assertEqual(saved['parameter_details'][f'{backend} postfit'],post)
                    self.assertIn('2.5',(root/'parameters.md').read_text(encoding='utf-8'))

    def test_legacy_presets_leave_new_cleanup_unselected_and_timeout_disabled(self):
        profile=runner.load_profile('cached','ThunderSTORM','meanshift')
        config=parameters.export_preset(profile,('drift','morphology'),103.5,8,10)
        config.pop('file_timeout_minutes',None)
        config.pop('pre_drift_postfit',None)
        config.pop('continue_on_error',None)
        with TemporaryDirectory() as directory:
            path=Path(directory)/'old.json'
            path.write_text(json.dumps(config))
            imported,stages=parameters.import_preset(path,'ThunderSTORM')
        self.assertEqual(stages,('drift','morphology'))
        self.assertEqual(imported.config['file_timeout_minutes'],0)
        self.assertIs(imported.config['continue_on_error'],False)
        self.assertFalse(parameters.values(imported.config,'ThunderSTORM pre-drift')['density'])


if __name__=='__main__':
    unittest.main()
