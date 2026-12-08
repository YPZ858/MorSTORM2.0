"""Inventory and cheaply validate the outputs needed to reuse a completed run.

New completions record hashes once. An unchanged size and modification time is
the fast path on later resumes. Legacy runs without an inventory get structural
checks; these cannot prove that a CSV was not shortened at a valid row boundary.
"""
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
import re


_BASE = ('run-config.json', 'stage-result.json', 'parameters.json',
         'parameters-preset.json', 'parameters.md')
_MORPHOLOGY = ('density.tif', 'density_smoothed.tif', 'mask.tif', 'labels.tif',
               'coordinates.csv', 'quantification-localizations.csv', 'render.json',
               'morphology.csv', 'assignments.csv', 'localization-objects.csv',
               'measurement-columns.json', 'morphology.properties', 'object-map.json')
_STAGES = {'localize', 'pre_drift_postfit', 'drift', 'postfit', 'reconstruct', 'morphology'}


def _output(result, section):
    metadata = result.get(section)
    if not isinstance(metadata, dict) or not isinstance(metadata.get('output'), str):
        raise ValueError(f'Missing completed {section} output metadata.')
    return metadata['output']


def expected_artifacts(config, result):
    """Return final tables/images and the reports needed to interpret them."""
    modules = config.get('modules')
    if (not isinstance(modules, (list, tuple)) or not modules
            or any(stage not in _STAGES for stage in modules)):
        raise ValueError('Invalid completed stage selection.')
    names = list(_BASE)
    if config.get('camera_reference'):
        names.append('camera-reference.json')
    if 'localize' in modules:
        names.append(_output(result, 'localization'))
    for stage, prefix in (('pre_drift_postfit', 'pre-drift'), ('postfit', 'postfit')):
        if stage in modules:
            names.extend((_output(result, stage), f'{prefix}-source.json',
                          f'{prefix}-settings.json', f'{prefix}-statistics.json'))
    if 'drift' in modules:
        names.extend(('drift.csv', 'corrected.csv', 'thunderstorm.csv', 'fitting-quality.json'))
        # The table entering drift controls exports; a chosen audit preset alone
        # does not turn an imported CSV into a Picasso compound dataset.
        if 'pre_drift_postfit' in modules:
            picasso = Path(_output(result, 'pre_drift_postfit')).suffix.lower() in ('.h5', '.hdf5')
        elif 'localize' in modules:
            picasso = Path(_output(result, 'localization')).suffix.lower() in ('.h5', '.hdf5')
        else:
            inp = config.get('input', {})
            fmt = str(inp.get('format', 'auto')).lower()
            picasso = (fmt == 'picasso' or (fmt not in ('csv', 'thunderstorm')
                       and Path(inp.get('path', '')).suffix.lower() in ('.h5', '.hdf5')))
        if picasso:
            names.append('picasso_corrected.hdf5')
    if 'reconstruct' in modules:
        names.extend((_output(result, 'reconstruct'), 'reconstruction.json',
                      'reconstruction-localizations.csv'))
    if 'morphology' in modules:
        names.extend(_MORPHOLOGY)
    names.extend(str(Path(name).with_suffix('.yaml')) for name in names.copy()
                 if Path(name).suffix.lower() in ('.h5', '.hdf5'))
    return list(dict.fromkeys(names))


def _contained(folder, name):
    if not isinstance(name, str) or not name or '\x00' in name or ':' in name:
        raise ValueError('Invalid artifact path.')
    normalized = name.replace('\\', '/')
    parts = normalized.split('/')
    if normalized.startswith('/') or any(part in ('', '.', '..') for part in parts):
        raise ValueError('Artifact paths must remain inside their result folder.')
    root = Path(folder)
    if root.is_symlink():
        raise ValueError('Symlinked result folders cannot establish completion.')
    candidate = root
    for part in parts:
        candidate = candidate/part
        if candidate.is_symlink():
            raise ValueError('Symlinked artifacts cannot establish completion.')
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root.resolve()) or not resolved.is_file():
        raise ValueError('Missing or external completed artifact.')
    return candidate


def _digest(path):
    digest = sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _json(path):
    with path.open(encoding='utf-8-sig') as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f'Expected a JSON object: {path.name}')
    return value


def _csv(path, *, allow_empty=False):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        first = next(reader, None)
    if not header or not any(header) or (first is None and not allow_empty):
        raise ValueError(f'Missing CSV header/data: {path.name}')
    if first is not None and len(first) != len(header):
        raise ValueError(f'Malformed first CSV record: {path.name}')
    return set(header)


def _tiff(path):
    import tifffile
    size = path.stat().st_size
    with tifffile.TiffFile(path) as image:
        if not len(image.pages):
            raise ValueError('Empty TIFF.')
        for page in image.pages:
            if page.imagewidth < 1 or page.imagelength < 1:
                raise ValueError('Invalid TIFF dimensions.')
            offsets, counts = page.dataoffsets, page.databytecounts
            if len(offsets) != len(counts) or not any(count > 0 for count in counts):
                raise ValueError('Missing TIFF pixel blocks.')
            if any(offset < 0 or count < 0 or offset+count > size for offset, count in zip(offsets, counts)):
                raise ValueError('Truncated TIFF pixel blocks.')


def _hdf(path):
    import h5py
    try:
        with h5py.File(path, 'r') as source:
            if 'locs' not in source or not isinstance(source['locs'], h5py.Dataset):
                raise ValueError('Missing Picasso localization dataset.')
            records = source['locs']
            if (records.ndim != 1 or len(records) < 1 or not records.dtype.names
                    or not {'frame', 'x', 'y'}.issubset(records.dtype.names)):
                raise ValueError('Invalid Picasso localization dataset.')
            # Touch the end chunks as well as metadata, without reading a large table.
            records[0]
            records[-1]
    except RuntimeError as error:
        raise ValueError('Unreadable Picasso localization dataset.') from error


def _yaml(path):
    import yaml
    try:
        with path.open(encoding='utf-8-sig') as stream:
            records = list(yaml.safe_load_all(stream))
    except yaml.YAMLError as error:
        raise ValueError('Malformed Picasso YAML metadata.') from error
    if not records or not any(isinstance(record, dict) and record for record in records):
        raise ValueError('Missing Picasso YAML metadata.')


def _integer(value):
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value) and value >= 0 and int(value) == value)


def _structure(folder, config, result, paths):
    json_values = {name: _json(path) for name, path in paths.items() if path.suffix.lower() == '.json'}
    if not _integer(result.get('localizations')) or result['localizations'] < 1:
        raise ValueError('Missing completed localization count.')
    if not _integer(result.get('last_frame')) or result['last_frame'] < 1:
        raise ValueError('Missing completed frame count.')
    modules = config['modules']
    for name in ('run-config.json', 'stage-result.json', 'parameters.json', 'parameters-preset.json'):
        if not json_values[name]:
            raise ValueError('Empty completed parameter/result report.')
    if list(json_values['run-config.json'].get('modules', [])) != list(modules):
        raise ValueError('Completed stage settings disagree.')
    stage_result = json_values['stage-result.json']
    if (stage_result.get('localizations') != result.get('localizations')
            or stage_result.get('last_frame') != result.get('last_frame')):
        raise ValueError('Completed result counts disagree.')
    if 'drift' in modules and json_values['fitting-quality.json'].get('status') not in ('passed', 'no_quality_columns'):
        raise ValueError('Completed fitting-quality check was not passed.')
    for stage, prefix in (('pre_drift_postfit', 'pre-drift'), ('postfit', 'postfit')):
        if stage in modules:
            statistics = json_values[f'{prefix}-statistics.json']
            metadata = result[stage]
            if (statistics.get('stage') != stage or statistics.get('output') != metadata['output']
                    or not _integer(statistics.get('input_rows')) or statistics['input_rows'] < 1
                    or not _integer(statistics.get('output_rows')) or statistics['output_rows'] < 1
                    or any(statistics.get(key) != metadata.get(key) for key in ('input_rows', 'output_rows'))):
                raise ValueError('Completed cleanup statistics disagree.')
    if 'reconstruct' in modules and json_values['reconstruction.json'] != result.get('reconstruct'):
        raise ValueError('Completed reconstruction metadata disagrees.')
    if 'morphology' in modules and json_values['render.json'] != result.get('render'):
        raise ValueError('Completed render metadata disagrees.')
    empty_objects = False
    metric_columns = set()
    if 'morphology' in modules:
        object_map = json_values['object-map.json']
        counts = [object_map.get(key) for key in ('objects', 'assigned_localizations', 'unassigned_localizations')]
        if not all(_integer(value) for value in counts) or sum(counts[1:]) != result['localizations']:
            raise ValueError('Completed object counts disagree.')
        empty_objects = counts[0] == 0
        measurement = json_values['measurement-columns.json']
        items = measurement.get('metrics')
        if isinstance(items, dict):
            items = [items]  # MATLAB table2struct serializes a singleton as an object.
        if not isinstance(items, list) or any(not isinstance(item, dict) or not isinstance(item.get('key'), str)
                                              or not isinstance(item.get('columns'), str) or not item['columns'] for item in items):
            raise ValueError('Missing completed measurement definitions.')
        keys = [item['key'] for item in items]
        metric_columns = {column for item in items for column in item['columns'].split(';') if column}
        expected = config.get('morphology', {}).get('metrics', result.get('morphology', {}).get('metrics'))
        if (not isinstance(expected, list) or len(set(expected)) != len(expected)
                or len(set(keys)) != len(keys) or set(keys) != set(expected)):
            raise ValueError('Completed measurement selection disagrees.')
    for name, path in paths.items():
        suffix = path.suffix.lower()
        if suffix == '.csv':
            header = _csv(path, allow_empty=name == 'morphology.csv' and empty_objects)
            required = {
                'morphology.csv': {'ObjectLabel', 'LocalizationCount'},
                'assignments.csv': {'row_id', 'label'},
                'coordinates.csv': {'x_nm', 'y_nm'},
                'quantification-localizations.csv': {'x_nm', 'y_nm'},
                'localization-objects.csv': {'row_id', 'ObjectLabel', 'label_col', 'label_row'},
                'drift.csv': {'frame', 'dx_nm', 'dy_nm'},
                'corrected.csv': {'frame', 'x_nm', 'y_nm'},
                'thunderstorm.csv': {'frame', 'x [nm]', 'y [nm]'},
                'reconstruction-localizations.csv': {'ReconstructionRowID', 'ReconstructionCol', 'ReconstructionRow'},
            }.get(name, set())
            if name == 'morphology.csv':
                required = required | metric_columns
            if not required.issubset(header):
                raise ValueError(f'Missing required CSV columns: {name}')
        elif suffix in ('.tif', '.tiff'):
            _tiff(path)
        elif suffix in ('.h5', '.hdf5'):
            _hdf(path)
        elif suffix in ('.yaml', '.yml'):
            _yaml(path)


def _paths(folder, config, result):
    paths = {name: _contained(folder, name) for name in expected_artifacts(config, result)}
    if any(path.stat().st_size == 0 for path in paths.values()):
        raise ValueError('An expected completed artifact is empty.')
    return paths


def completion_record(folder, config, result, fingerprint=None):
    """Capture an output inventory once, after the full selected pipeline passed."""
    paths = _paths(folder, config, result)
    _structure(folder, config, result, paths)
    fingerprint = fingerprint or _digest
    inventory = {}
    for name, path in paths.items():
        before = path.stat()
        digest = fingerprint(path)
        after = path.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError('Completed artifacts changed while recording their inventory.')
        if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', digest):
            raise ValueError('Invalid artifact fingerprint.')
        inventory[name] = {'size_bytes': after.st_size, 'mtime_ns': after.st_mtime_ns,
                           'sha256': digest.lower()}
    if any((path.stat().st_size, path.stat().st_mtime_ns) !=
           (inventory[name]['size_bytes'], inventory[name]['mtime_ns']) for name, path in paths.items()):
        raise ValueError('Completed artifacts changed while recording their inventory.')
    return {'resume_artifacts': inventory}


def validate_artifacts(folder, config, result, manifest, *, fingerprint=None):
    """Fail closed on missing, malformed or changed required result artifacts."""
    try:
        paths = _paths(folder, config, result)
        observed_stats = {name: (path.stat().st_size, path.stat().st_mtime_ns) for name, path in paths.items()}
        fingerprint = fingerprint or _digest
        inventory = manifest.get('resume_artifacts')
        if 'resume_artifacts' in manifest:
            if not isinstance(inventory, dict) or not set(paths).issubset(inventory):
                return False
            for name, path in paths.items():
                entry = inventory[name]
                if not isinstance(entry, dict):
                    return False
                size, mtime, digest = entry.get('size_bytes'), entry.get('mtime_ns'), entry.get('sha256')
                if (not isinstance(size, int) or isinstance(size, bool) or size < 1
                        or not isinstance(mtime, int) or isinstance(mtime, bool)
                        or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', digest)):
                    return False
                observed = path.stat()
                if observed.st_size != size:
                    return False
                if observed.st_mtime_ns != mtime and fingerprint(path) != digest.lower():
                    return False
        _structure(folder, config, result, paths)
        if any((path.stat().st_size, path.stat().st_mtime_ns) != observed_stats[name]
               for name, path in paths.items()):
            return False
        return True
    except (OSError, ValueError, TypeError, KeyError, IndexError, csv.Error, OverflowError):
        return False
