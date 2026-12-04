from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import h5py
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'gui'))
import input_quality


class InputQuality(unittest.TestCase):
    def test_coordinate_tables_and_unrelated_fields_remain_supported(self):
        table = pd.DataFrame({'frame': [2, 4], 'x_nm': [1., 2.], 'y_nm': [3., 4.],
                              'offset [photon]': [-4., np.nan], 'sigma_note': [0, 0]})
        original = table.copy(deep=True)
        diagnostic = input_quality.check(table)
        self.assertEqual(diagnostic['status'], 'no_quality_columns')
        self.assertEqual(diagnostic['rows'], 2)
        self.assertEqual(diagnostic['quality_columns'], [])
        pd.testing.assert_frame_equal(table, original)

    def test_counts_are_row_union_and_no_rows_are_changed(self):
        table = pd.DataFrame({'frame': [1, 2, 3, 4, 5],
                              'intensity [photon]': [0., 2., -1., np.inf, 10.],
                              'sigma [nm]': [100., 0., 100., 100., 100.],
                              'uncertainty [nm]': [np.nan, 2., 3., 4., 5.]})
        original = table.copy(deep=True)
        with self.assertRaises(input_quality.InvalidFits) as caught:
            input_quality.check(table)
        diagnostic = caught.exception.diagnostics
        self.assertEqual(diagnostic['invalid_rows'], 4)
        self.assertEqual(diagnostic['invalid_by_column'],
                         {'intensity [photon]': 3, 'sigma [nm]': 1, 'uncertainty [nm]': 1})
        self.assertIn('4 invalid rows out of 5', str(caught.exception))
        self.assertIn('Pre-drift cleanup and set a valid quality filter', str(caught.exception))
        self.assertIn('Pre-drift cleanup alone first', str(caught.exception))
        pd.testing.assert_frame_equal(table, original)

    def test_picasso_fields_and_positive_boundary_values(self):
        tiny = np.nextafter(0., 1.)
        table = pd.DataFrame({key: [tiny, 1., 1e100] for key in ('photons', 'sx', 'sy', 'lpx', 'lpy')})
        self.assertEqual(input_quality.check(table)['invalid_rows'], 0)
        for value in (0., -0., -1., np.inf, -np.inf, np.nan):
            with self.subTest(value=value):
                changed = table.copy()
                changed.loc[1, 'lpx'] = value
                with self.assertRaises(input_quality.InvalidFits) as caught:
                    input_quality.check(changed)
                self.assertEqual(caught.exception.diagnostics['invalid_rows'], 1)
        table['lpy'] = pd.Series([1, pd.NA, 3], dtype='Float64')
        with self.assertRaises(input_quality.InvalidFits):
            input_quality.check(table)

    def test_streaming_csv_and_hdf_match_table_counts_and_leave_files_intact(self):
        table = pd.DataFrame({'frame': [0, 1, 2, 3, 4],
                              'photons': [0., 10., 11., 12., 13.],
                              'sx': [1., 1., -1., 1., 1.],
                              'lpx': [np.nan, 2., 3., np.inf, 5.],
                              'unused': [0., 0., 0., 0., 0.]})
        with self.assertRaises(input_quality.InvalidFits) as table_error:
            input_quality.check(table)
        expected = table_error.exception.diagnostics
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            csv = folder/'localizations.csv'
            table.to_csv(csv, index=False)
            hdf = folder/'localizations.hdf5'
            with h5py.File(hdf, 'w') as output:
                output['locs'] = table.to_records(index=False)
            for path in (csv, hdf):
                before = path.read_bytes()
                with self.assertRaises(input_quality.InvalidFits) as file_error:
                    input_quality.check_file(path, chunksize=2)
                self.assertEqual(file_error.exception.diagnostics, expected)
                self.assertEqual(path.read_bytes(), before)

    def test_valid_and_coordinate_only_files_and_cli(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            for columns in ({'frame': [0, 1], 'x_nm': [1., 2.]},
                            {'frame': [0, 1], 'photons': [10., 20.], 'sx': [1., 2.]}):
                table = pd.DataFrame(columns)
                expected = input_quality.check(table)
                csv, hdf = folder/'locs.csv', folder/'locs.h5'
                table.to_csv(csv, index=False)
                with h5py.File(hdf, 'w') as output:
                    output['locs'] = table.to_records(index=False)
                for path in (csv, hdf):
                    self.assertEqual(input_quality.check_file(path, chunksize=1), expected)
                output, errors = StringIO(), StringIO()
                with redirect_stdout(output), redirect_stderr(errors):
                    self.assertEqual(input_quality.main([str(csv)]), 0)
                self.assertEqual(json.loads(output.getvalue()), expected)
                self.assertEqual(errors.getvalue(), '')
            pd.DataFrame({'photons': [0.]}).to_csv(csv, index=False)
            output, errors = StringIO(), StringIO()
            with redirect_stdout(output), redirect_stderr(errors):
                self.assertEqual(input_quality.main([str(csv)]), 2)
            self.assertEqual(json.loads(output.getvalue())['invalid_rows'], 1)
            self.assertIn('finite and positive', errors.getvalue())


if __name__ == '__main__':
    unittest.main()
