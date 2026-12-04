"""Exactness regression tests for the allocation-reduced MeanShift helpers.

The vectorized oracle follows the GPL-3.0-or-later MeanShift port derived
from Fazekas, Shaw and Veatch (2021); see the native module's notices.
"""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from morstorm_b.native import meanshift


def vectorized_iterate(d, start, delta, maxiter, progress=None):
    """The previously validated vectorized implementation, retained as oracle."""
    shift = np.asarray(start, dtype=float).copy()
    change = np.ones(len(shift))
    iterations = 0
    discount = np.sqrt(2.0) ** 2
    while np.all(change != 0) and iterations < maxiter and not np.isnan(shift[0]):
        residual = d - shift
        squared = residual[:, 0] ** 2 + residual[:, 1] ** 2
        if d.shape[1] == 3:
            squared += residual[:, 2] ** 2 / discount
        selection = np.sqrt(squared) < delta
        selected = d[selection]
        new = (np.array([np.mean(selected[:, j].copy()) for j in range(len(shift))])
               if len(selected) else np.full(len(shift), np.nan))
        change = new - shift
        shift = new
        iterations += 1
        if progress is not None and (iterations == 1 or iterations % 10 == 0):
            progress(iterations)
    return shift, iterations


def vectorized_xy_radii(d, shift):
    residual = d[:, :2] - shift[:2]
    return np.sqrt(residual[:, 0] ** 2 + residual[:, 1] ** 2)


def layouts(data):
    spaced = np.empty((len(data), data.shape[1] * 2))
    spaced[:, ::2] = data
    return (data, np.asfortranarray(data), data[::2], data[::-1], spaced[:, ::2])


def fixture(name):
    root = Path(__file__).parent / 'golden'
    manifest = json.loads((root / 'cases.json').read_text(encoding='utf-8'))
    case = next(item for item in manifest['cases'] if item['name'] == name)
    with np.load(root / case['file'], allow_pickle=False) as data:
        columns = ['frame', 'x_nm', 'y_nm'] + (['z_nm'] if case['dimensions'] == 3 else [])
        table = pd.DataFrame(data['localizations'], columns=columns)
    return table, deepcopy(case['config'])


class MeanShiftAllocationExactness(unittest.TestCase):
    def assert_same_bits(self, actual, expected):
        self.assertEqual(actual.dtype, expected.dtype)
        np.testing.assert_array_equal(actual.view(np.uint64), expected.view(np.uint64))

    def test_iterate_matches_prior_vectorized_reference_bitwise(self):
        rng = np.random.default_rng(7324)
        for dim in (2, 3):
            for count in (0, 1, 5, 31, 64, 127, 128, 129, 1000, 1001):
                data = rng.normal(0, 100, size=(count, dim))
                for layout_index, array in enumerate(layouts(data)):
                    before = array.copy()
                    for delta in (0., 1e-12, 30., 100., np.inf):
                        with self.subTest(dim=dim, rows=count, layout=layout_index, delta=delta):
                            start = np.zeros(dim)
                            expected, expected_iterations = vectorized_iterate(array, start, delta, 12)
                            actual, actual_iterations = meanshift._iterate(array, start, delta, 12)
                            self.assertEqual(actual_iterations, expected_iterations)
                            self.assert_same_bits(actual, expected)
                            np.testing.assert_array_equal(array, before)
                            np.testing.assert_array_equal(start, np.zeros(dim))

            boundary = np.zeros((20, dim))
            boundary[:, 0] = np.resize([0., 100., np.nextafter(100., 0.),
                                        np.nextafter(100., np.inf), -100.], len(boundary))
            if dim == 3:
                boundary[:, 2] = np.resize([0., 100., np.sqrt(2.) * 100,
                                            np.nextafter(np.sqrt(2.) * 100, 0.)], len(boundary))
            for start in (np.zeros(dim), np.full(dim, 100.), np.full(dim, np.nan)):
                for delta in (np.nextafter(100., 0.), 100., np.nextafter(100., np.inf)):
                    with self.subTest(dim=dim, boundary=True, start=start.tolist(), delta=delta):
                        expected, expected_iterations = vectorized_iterate(boundary, start, delta, 12)
                        actual, actual_iterations = meanshift._iterate(boundary, start, delta, 12)
                        self.assertEqual(actual_iterations, expected_iterations)
                        self.assert_same_bits(actual, expected)

    def test_xy_radii_matches_prior_vectorized_reference_bitwise(self):
        rng = np.random.default_rng(876)
        for dim in (2, 3):
            for count in (0, 1, 31, 128, 129, 1001):
                data = rng.normal(0, 100, size=(count, dim))
                for layout_index, array in enumerate(layouts(data)):
                    before = array.copy()
                    for shift in (np.zeros(2), np.array([2.**-30, -5.]), np.array([1e16, -1e16])):
                        with self.subTest(dim=dim, rows=count, layout=layout_index, shift=shift.tolist()):
                            expected = vectorized_xy_radii(array, shift)
                            actual = meanshift._xy_radii(array, shift)
                            self.assert_same_bits(actual, expected)
                            np.testing.assert_array_equal(array, before)
        tiny = np.nextafter(0., 1.)
        huge = np.sqrt(np.finfo(float).max) * .75
        boundary = np.array([[0., -0.], [1., 0.], [np.nextafter(1., 0.), 0.],
                             [np.nextafter(1., np.inf), 0.], [3., 4.],
                             [tiny, -tiny], [huge, huge]])
        for array in layouts(boundary):
            with np.errstate(over='ignore', under='ignore', invalid='ignore'):
                self.assert_same_bits(meanshift._xy_radii(array, np.zeros(2)),
                                      vectorized_xy_radii(array, np.zeros(2)))

    def test_progress_does_not_change_estimate_or_metadata(self):
        for name in ('baseline_2d', 'baseline_3d'):
            with self.subTest(fixture=name):
                table, config = fixture(name)
                original_table = table.copy(deep=True)
                events = []
                plain_curve, plain_metadata = meanshift.estimate(table, config)
                progress_curve, progress_metadata = meanshift.estimate(table, {**config, '_progress': events.append})
                self.assert_same_bits(progress_curve, plain_curve)
                self.assertEqual(json.dumps(progress_metadata, sort_keys=True),
                                 json.dumps(plain_metadata, sort_keys=True))
                pd.testing.assert_frame_equal(table, original_table)
                self.assertEqual(events[0]['phase'], 'prepare')
                self.assertEqual(events[-1]['phase'], 'solve')
                completed = [event for event in events if event['phase'] == 'pair_done']
                self.assertEqual([event['index'] for event in completed], list(range(1, events[0]['total'] + 1)))
                self.assertTrue(any(event['phase'] == 'iterate' and event['iteration'] > 0 for event in events))

    def test_frozen_baselines_match_prior_vectorized_helpers(self):
        for name in ('baseline_2d', 'baseline_3d'):
            with self.subTest(fixture=name):
                table, config = fixture(name)
                actual, actual_metadata = meanshift.estimate(table, config)
                with patch.object(meanshift, '_iterate', vectorized_iterate), \
                        patch.object(meanshift, '_xy_radii', vectorized_xy_radii):
                    expected, expected_metadata = meanshift.estimate(table, config)
                self.assert_same_bits(actual, expected)
                self.assertEqual(json.dumps(actual_metadata, sort_keys=True),
                                 json.dumps(expected_metadata, sort_keys=True))


if __name__ == '__main__':
    unittest.main()
