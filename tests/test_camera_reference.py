from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import tifffile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'gui'))
import camera_reference
import parameters
import runner


class CameraReference(unittest.TestCase):
    def test_poisson_gaussian_reference_and_clipping(self):
        rng = np.random.default_rng(31)
        yy,xx = np.mgrid[:256,:256]
        photons = 15+180*(xx/255)**2+80*yy/255
        stack = np.rint(110+1.7*rng.poisson(photons,size=(40,256,256))+rng.normal(0,4,size=(40,256,256)))
        stack[:,:64,:] = 4095
        with TemporaryDirectory() as directory:
            path = Path(directory)/'raw.tif'
            movie = stack.astype(np.uint16)
            tifffile.imwrite(path,movie,photometric='minisblack',compression='deflate',metadata={'axes':'TYX'})
            report,points = camera_reference.analyze(path,pairs=20,tile_size=64)
            self.assertEqual(report['intensity']['detected_clipping_ceiling_adu'],4095)
            self.assertGreater(report['sampling']['rejected_tiles'],0)
            self.assertAlmostEqual(report['fit']['slope_adu'],1.7,delta=.12)
            self.assertAlmostEqual(report['fit']['effective_offset_adu'],110-16/1.7,delta=7)
            self.assertAlmostEqual(report['fit']['effective_counts_per_adu'],1/1.7,delta=.045)
            self.assertLess(report['fit']['holdout_relative_residual'],.1)
            record = camera_reference.reference_record(report)
            self.assertEqual(record['estimated_parameters'],['offset','photons2adu'])
            self.assertEqual(set(record['model_encoding_settings']),{'isemgain','gainem','readoutnoise','quantumefficiency'})
            self.assertNotIn('path',record['source'])
            profile = runner.load_profile('raw','ThunderSTORM','meanshift')
            fields = parameters.values(profile.config,'ThunderSTORM')
            fields.update(report['thunderstorm_reference'])
            parameters.set_values(profile.config,'ThunderSTORM',fields)
            profile.config['camera_reference'] = record
            self.assertTrue(camera_reference.matches_settings(parameters.values(profile.config,'ThunderSTORM'),record))
            preset = Path(directory)/'preset.json'
            runner.save_json(preset,parameters.export_preset(profile,('localize',),87.21,8,10))
            restored,_ = parameters.import_preset(preset,'Picasso')
            self.assertEqual(restored.config['input']['pixel_size_nm'],87.21)
            self.assertEqual(restored.config['camera_reference']['settings'],record['settings'])
            self.assertEqual(restored.config['camera_reference']['estimated_parameters'],['offset','photons2adu'])
            changed = deepcopy(fields)
            changed['photons2adu'] = 9
            self.assertFalse(camera_reference.matches_settings(changed,record))
            np.testing.assert_array_equal(tifffile.imread(path),movie)
            self.assertEqual(points.shape[1],8)
            trimmed,_ = camera_reference.analyze(path,pairs=20,tile_size=64,skip_frames=4)
            self.assertGreaterEqual(min(trimmed['sampling']['pair_start_frames_1based']),5)
            self.assertEqual(trimmed['sampling']['skipped_initial_frames'],4)
            camera_reference.save_report(Path(directory)/'report',report,points)
            self.assertTrue((Path(directory)/'report/camera-reference.md').is_file())

    def test_constant_input_and_cancellation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)/'constant.tif'
            tifffile.imwrite(path,np.full((8,64,64),100,dtype=np.uint16),photometric='minisblack')
            with self.assertRaisesRegex(ValueError,'Too few'):
                camera_reference.analyze(path,pairs=4,tile_size=32)
            with self.assertRaises(camera_reference.Cancelled):
                camera_reference.analyze(path,cancelled=lambda:True)

    def test_signed_effective_offset_and_invalid_inputs(self):
        profile = runner.load_profile('raw','ThunderSTORM','meanshift')
        values = parameters.values(profile.config,'ThunderSTORM')
        values['offset'] = -15
        parameters.set_values(profile.config,'ThunderSTORM',values)
        self.assertEqual(float(parameters.values(profile.config,'ThunderSTORM')['offset']),-15)
        for offset in (float('inf'),float('nan')):
            values['offset'] = offset
            with self.assertRaises(ValueError):
                parameters.set_values(profile.config,'ThunderSTORM',values)
