"""Check existing fitting-quality fields without changing localization rows.

This is a numerical-validity gate, not a physical PSF-width or photon cutoff.
Coordinate-only tables remain supported when fitting-quality fields are absent.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd


QUALITY_FIELDS = frozenset((
    'intensity [photon]', 'sigma [nm]', 'sigma1 [nm]', 'sigma2 [nm]',
    'sigma', 'sigma1', 'sigma2', 'uncertainty [nm]',
    'photons', 'sx', 'sy', 'lpx', 'lpy',
))


class InvalidFits(ValueError):
    """Invalid rows were found; diagnostics retain counts for the run record."""
    def __init__(self, diagnostics):
        self.diagnostics = diagnostics
        counts = ', '.join(f'{name}: {count:,}' for name, count in diagnostics['invalid_by_column'].items() if count)
        super().__init__(
            f"Fitting-quality check found {diagnostics['invalid_rows']:,} invalid rows out of "
            f"{diagnostics['rows']:,} ({counts}). Fitting intensity, width and uncertainty "
            'must be finite and positive when present. Skip bad initial frames or enable '
            'Pre-drift cleanup and set a valid quality filter. For a separate cleanup run, run '
            'Pre-drift cleanup alone first, then use the filtered table for drift. '
            'The original localization table has not been changed.')


def _columns(names):
    return [name for name in names if str(name).strip().lower() in QUALITY_FIELDS]


def _summary(columns):
    return {'status': 'passed' if columns else 'no_quality_columns', 'rows': 0,
            'quality_columns': list(columns), 'invalid_rows': 0,
            'invalid_by_column': {name: 0 for name in columns}}


def _accumulate(summary, table):
    invalid = np.zeros(len(table), dtype=bool)
    for name in summary['quality_columns']:
        values = pd.to_numeric(table[name], errors='coerce').to_numpy(dtype=float, na_value=np.nan)
        bad = ~np.isfinite(values) | (values <= 0)
        summary['invalid_by_column'][name] += int(np.count_nonzero(bad))
        invalid |= bad
    summary['rows'] += len(table)
    summary['invalid_rows'] += int(np.count_nonzero(invalid))


def _finish(summary):
    if summary['invalid_rows']:
        summary['status'] = 'invalid_fits'
        raise InvalidFits(summary)
    return summary


def check(table):
    """Return diagnostic counts, or raise InvalidFits; never modify the table."""
    summary = _summary(_columns(table.columns))
    _accumulate(summary, table)
    return _finish(summary)


def check_file(path, *, chunksize=65536):
    """Check a ThunderSTORM CSV or Picasso HDF5 with bounded chunk memory."""
    if isinstance(chunksize, bool) or not isinstance(chunksize, int) or chunksize < 1:
        raise ValueError('Fitting-quality chunk size must be a positive integer.')
    path = Path(path)
    if path.suffix.lower() in ('.h5', '.hdf5'):
        import h5py
        with h5py.File(path, 'r') as source:
            if 'locs' not in source or not source['locs'].dtype.names:
                raise ValueError('Picasso HDF5 requires a compound /locs dataset.')
            locs = source['locs']
            selected = _columns(locs.dtype.names)
            summary = _summary(selected)
            fields = selected or list(locs.dtype.names[:1])
            for start in range(0, len(locs), chunksize):
                records = locs.fields(fields)[start:start + chunksize]
                _accumulate(summary, pd.DataFrame.from_records(records))
    elif path.suffix.lower() == '.csv':
        header = pd.read_csv(path, nrows=0).columns
        selected = _columns(header)
        summary = _summary(selected)
        # One existing column suffices to count coordinate-only table rows.
        fields = selected or list(header[:1])
        for table in pd.read_csv(path, usecols=fields, chunksize=chunksize):
            _accumulate(summary, table)
    else:
        raise ValueError('Fitting-quality input must be a CSV or Picasso HDF5 localization table.')
    return _finish(summary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--report', type=Path, help='Write diagnostic JSON on passed or invalid fitting checks')
    args = parser.parse_args(argv)
    try:
        diagnostic = check_file(args.input)
    except InvalidFits as error:
        if args.report:
            args.report.write_text(json.dumps(error.diagnostics,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
        print(json.dumps(error.diagnostics, ensure_ascii=False), flush=True)
        print(str(error), file=sys.stderr, flush=True)
        return 2
    except (OSError, ValueError, KeyError) as error:
        print(str(error), file=sys.stderr, flush=True)
        return 2
    if args.report:
        args.report.write_text(json.dumps(diagnostic,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps(diagnostic, ensure_ascii=False), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
