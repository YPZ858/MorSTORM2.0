"""Run native post-fitting and reconstruction on an existing localization table."""
import base64
from importlib import import_module
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import numpy as np


def stage_prefix(stage):
    return {'pre_drift_postfit': 'pre-drift', 'postfit': 'postfit', 'reconstruct': 'reconstruct'}[stage]


def cleanup_is_noop(config, stage):
    """Whether the selected cleanup group has no enabled operations.

    Blank formula only disables the formula operation. Numeric zero remains an
    active Picasso bound, and meaningful ThunderSTORM expressions are untouched.
    """
    if stage not in ('pre_drift_postfit', 'postfit'):
        raise ValueError(f'Unsupported cleanup stage: {stage}')
    settings = config.get(stage, {})
    if config['parameter_preset'] == 'Picasso':
        return (not settings.get('link', False)
                and settings.get('min_photons') is None
                and settings.get('max_precision_nm') is None)
    formula = settings.get('formula')
    if formula is not None and not isinstance(formula, str):
        raise ValueError('ThunderSTORM filter expression must be text or blank.')
    has_formula = bool(formula and formula.strip())
    return not (has_formula or any(settings.get(key, False) for key in ('duplicates', 'density', 'merge')))


def _passthrough(pipeline, source, config, output, prefix):
    """Retain the complete table and sidecar when cleanup is optional and empty."""
    path = Path(source['path'])
    picasso_input = config['parameter_preset'] == 'Picasso'
    allowed = ('.h5', '.hdf5') if picasso_input else ('.csv',)
    if path.suffix.lower() not in allowed:
        kind = 'Picasso HDF5' if picasso_input else 'ThunderSTORM CSV'
        raise ValueError(f'{kind} cleanup requires a matching localization table.')
    sidecar = path.with_suffix('.yaml') if picasso_input else None
    if sidecar is not None and not sidecar.is_file():
        raise ValueError('Picasso post-fitting requires a Picasso HDF5 table with its matching YAML file.')
    count = len(pipeline.read_localizations(str(path), source).table)
    target = output / (prefix + ('.hdf5' if picasso_input else '.csv'))
    if path.resolve() != target.resolve():
        shutil.copyfile(path, target)
    if sidecar is not None:
        destination = target.with_suffix('.yaml')
        if sidecar.resolve() != destination.resolve():
            shutil.copyfile(sidecar, destination)
    with (output/f'{prefix}-processing.log').open('a', encoding='utf-8') as handle:
        handle.write('No operations enabled; input copied unchanged (including any YAML sidecar).\n')
    return {**source, 'path': str(target)}, {
        'output': target.name, 'input_rows': count, 'output_rows': count,
        'operations': [], 'status': 'no_op', 'passthrough': True,
        'reason': 'No cleanup operations enabled'}


def _native_error(log_path):
    """Read a bounded diagnostic prefix, without treating stack frames as errors."""
    try:
        with log_path.open('rb') as handle:
            text = handle.read(65536).decode('utf-8', errors='replace')
    except OSError:
        return None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(('at ', '...', 'Picked up ')):
            continue
        if re.search(r'(?:^|\s)(?:[\w$]+\.)*[\w$]*(?:Exception|Error)\s*(?::|$)|'
                     r'(?:semantic|syntax) error:|^error[:\s]', line, re.I):
            return line[:1000]
    return None


def _failure(prefix, message, log_path, operations, *, inspect_log=True):
    parts = [f'{prefix}: ThunderSTORM {message}.']
    for operation in operations:
        if operation.startswith('action=filter formula=[') and operation.endswith(']'):
            formula = operation[len('action=filter formula=['):-1]
            parts.append(f'Filter expression: {formula!r}.')
    native = _native_error(log_path) if inspect_log else None
    if native:
        parts.append(f'Native error: {native}')
    parts.append(f'See {log_path.name}.')
    return RuntimeError(' '.join(parts))


def thunderstorm(pipeline, source, config, output, operations=(), reconstruction=False, prefix='postfit'):
    locs = pipeline.read_localizations(source['path'], source)
    table = locs.table.copy()
    # The native CSV importer understands ThunderSTORM names and units.
    table.rename(columns={axis: f'{axis[0]} [nm]' for axis in locs.axes}, inplace=True)
    if 'id' not in table:
        table.insert(0, 'id', np.arange(1, len(table) + 1))
    supported = re.compile(r'^(id|frame|[xyz]|sigma[12]?|intensity|uncertainty(?:_z)?|offset|bkgstd|chi2|detections)(?: \[[^\]]+\])?$')
    needed = {'id', 'frame', 'x [nm]', 'y [nm]', 'z [nm]'}
    columns = [name for name in table if name in needed or (not reconstruction and supported.fullmatch(name))]
    diagnostic_prefix = 'reconstruct' if reconstruction else prefix
    with (output/f'{diagnostic_prefix}-processing.log').open('a', encoding='utf-8') as handle:
        handle.write('Imported ThunderSTORM columns: '+json.dumps(columns, ensure_ascii=False)+'\n')
    labels = {name.split(' [')[0] for name in columns}
    merging = any(op.startswith('action=merge ') for op in operations)
    if merging and 'uncertainty' in labels:
        has_sigma = 'sigma' in labels or {'sigma1', 'sigma2'} <= labels
        if not has_sigma or not {'intensity', 'bkgstd'} <= labels:
            raise ValueError('ThunderSTORM Merge needs sigma, intensity and background deviation (bkgstd) to recalculate uncertainty. Export the complete fitting table.')
        if 'localize' not in config.get('modules', ()) and not {'intensity [photon]', 'bkgstd [photon]'} <= set(columns):
            raise ValueError('Export intensity and bkgstd in photons before merging a table with uncertainty.')
    if any(op.startswith('action=duplicates ') for op in operations) and 'uncertainty' not in labels:
        raise ValueError('ThunderSTORM Remove duplicates requires the fitting uncertainty column.')
    if any(op.startswith('action=density ') and 'dimensions=3D' in op for op in operations) and 'z' not in labels:
        raise ValueError('ThunderSTORM 3D density filtering requires a Z column.')
    staged = output / ('reconstruction-input.csv' if reconstruction else f'{prefix}-input.csv')
    table[columns].to_csv(staged, index=False, float_format='%.17g', na_rep='NaN')
    exported = output / f'{prefix}.csv'
    image = output / 'thunderstorm-reconstruction.tif'
    fiji = Path(config['morphology']['fiji_dir'])
    bridge = import_module(f'{pipeline.__package__}.bridge')
    ij = sorted((fiji / 'jars').glob('ij-*.jar'), key=bridge._version)[-1]
    plugin = next(p for p in sorted((fiji / 'plugins').glob('*.jar')) if re.search(r'thunder.*storm', p.name, re.I))
    candidates = sorted((fiji / 'java').glob('**/bin/java.exe' if os.name == 'nt' else '**/bin/java'))
    java = str(candidates[-1]) if candidates else 'java'
    cp = os.pathsep.join(map(str, (bridge.resource('morstorm-morphology.jar'), ij, plugin, fiji / 'jars' / '*')))
    pixel = source['pixel_size_nm']
    render = config.get('reconstruction', {})
    magnification = pixel / render.get('pixel_size_nm', 10)
    renderer = render.get('renderer', 'Histograms')
    # Explicit manual bounds preserve negative or drift-shifted coordinates.
    xy = locs.table[['x_nm', 'y_nm']].to_numpy() / pixel
    left, top = np.floor(xy.min(axis=0) - 1)
    width, height = np.ceil(xy.max(axis=0) + 1) - [left, top]
    if reconstruction and math.ceil(width*magnification)*math.ceil(height*magnification) > 100_000_000:
        raise ValueError('ThunderSTORM reconstruction is too large. Increase the reconstruction pixel size.')
    render_options = (f'autosize=manual imleft={left:g} imtop={top:g} imwidth={width:g} imheight={height:g} '
                      f'renderer=[{renderer}] magnification={magnification:.17g} shifts={render.get("averages", 2)} avg=0 '
                      f'threeD=false colorizeZ=false')
    exports = ' '.join(f'{name.split(" [")[0]}=true' for name in columns)
    if merging and 'detections' not in labels:
        exports += ' detections=true'
    settings = output / ('reconstruction-settings.txt' if reconstruction else f'{prefix}-settings.txt')
    camera = config.get('localization', {}).get('camera_options')
    if not camera:
        camera = f'pixelsize={pixel:.17g} isemgain=false photons2adu=1 offset=0'
    lines = [staged.as_posix(), '-' if reconstruction else exported.as_posix(),
             image.as_posix() if reconstruction else '-',
             camera, exports, render_options, *operations]
    if any(any(char in line for char in '\r\n') for line in lines):
        raise ValueError('ThunderSTORM options must each occupy one line.')
    if any(char in staged.as_posix() + exported.as_posix() for char in '[]'):
        raise ValueError('ThunderSTORM macro paths cannot contain square brackets.')
    settings.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    macro = Path(__file__).with_name('thunderstorm_table.ijm')
    encoded = [base64.b64encode(str(path).encode()).decode() for path in (macro, settings)]
    log_path = settings.with_suffix('.log')
    try:
        with log_path.open('w', encoding='utf-8') as log:
            subprocess.run([java, '-Djava.awt.headless=false', '-Dfile.encoding=UTF-8', f'-Dplugins.dir={fiji}',
                            '-cp', cp, 'MorstormThunderstorm', '--base64', *encoded], check=True,
                           stdout=log, stderr=subprocess.STDOUT, timeout=3600)
    except subprocess.TimeoutExpired as error:
        raise _failure(diagnostic_prefix, f'table operation timed out after {error.timeout} seconds',
                       log_path, operations, inspect_log=False) from error
    except subprocess.CalledProcessError as error:
        raise _failure(diagnostic_prefix, 'table operation failed', log_path, operations) from error
    target = image if reconstruction else exported
    marker = settings.with_suffix('.txt.done')
    finished = marker.is_file() and marker.read_text(encoding='utf-8') == 'complete'
    if not finished or not target.is_file() or not target.stat().st_size:
        raise _failure(diagnostic_prefix, f'did not complete the expected output {target.name}', log_path, operations)
    if reconstruction:
        linked = locs.table.copy()
        # Pixel indices refer to the reconstruction grid, before ASH smoothing.
        grid = np.floor((xy-[left,top])*magnification).astype(np.int64)
        for name in ('ReconstructionRowID', 'ReconstructionCol', 'ReconstructionRow'):
            if name in linked:
                preserved = 'source_'+name
                while preserved in linked:
                    preserved = 'source_'+preserved
                linked.rename(columns={name:preserved}, inplace=True)
        linked.insert(0,'ReconstructionRowID',np.arange(1,len(linked)+1))
        linked.insert(1,'ReconstructionCol',grid[:,0])
        linked.insert(2,'ReconstructionRow',grid[:,1])
        linked.to_csv(output/'reconstruction-localizations.csv', index=False, float_format='%.17g')
        metadata = {'output': image.name, 'pixel_size_nm': render.get('pixel_size_nm', 10),
                    'origin_nm': [float(left*pixel), float(top*pixel)], 'renderer': renderer,
                    'localization_table': 'reconstruction-localizations.csv',
                    'coordinate_rule': 'zero-based floor indices in the base reconstruction grid; ASH distributes intensity'}
        (output/'reconstruction.json').write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf-8')
        return source, metadata
    result = {'path': str(exported), 'format': 'thunderstorm', 'coordinate_unit': 'nm',
              'frame_base': 1, 'pixel_size_nm': pixel}
    count = len(pipeline.read_localizations(exported, result).table)
    return result, {'output': exported.name, 'input_rows': len(table), 'output_rows': count,
                    'operations': list(operations)}


def picasso(pipeline, source, config, output, section='postfit', prefix='postfit'):
    from picasso import io, postprocess

    settings = {'min_photons': None, 'max_precision_nm': None, 'link': False,
                'link_nm': 20, 'dark_frames': 1, **config.get(section, {})}
    path = Path(source['path'])
    if path.suffix.lower() not in ('.h5', '.hdf5') or not path.with_suffix('.yaml').is_file():
        raise ValueError('Picasso post-fitting requires a Picasso HDF5 table with its matching YAML file.')
    locs, info = io.load_locs(str(path))
    count = len(locs)
    pixel = source['pixel_size_nm']
    keep = np.ones(count, dtype=bool)
    minimum = settings.get('min_photons')
    maximum = settings.get('max_precision_nm')
    linking = settings.get('link')
    if linking or maximum is not None:
        if not {'lpx', 'lpy'}.issubset(locs.dtype.names):
            raise ValueError('Picasso precision filtering and Link require the lpx and lpy columns.')
        keep &= np.isfinite(locs.lpx) & np.isfinite(locs.lpy) & (locs.lpx > 0) & (locs.lpy > 0)
    if minimum is not None:
        if 'photons' not in locs.dtype.names:
            raise ValueError('Photon filtering requires the Picasso photons column.')
        keep &= np.isfinite(locs.photons) & (locs.photons >= minimum)
    if maximum is not None:
        keep &= np.maximum(locs.lpx, locs.lpy)*pixel <= maximum
    locs = locs[keep]
    if linking:
        locs = postprocess.link(locs, info, r_max=settings['link_nm']/pixel,
                                max_dark_time=settings['dark_frames'], remove_ambiguous_lengths=False)
    if not len(locs):
        raise ValueError('Picasso post-fitting removed every localization.')
    target = output / f'{prefix}.hdf5'
    # Preserve already corrected coordinates, including negative positions at the field edge.
    import h5py
    with h5py.File(target, 'w') as handle:
        handle.create_dataset('locs', data=locs)
    label = 'Pre-drift post-fitting' if section=='pre_drift_postfit' else 'Post-fitting'
    io.save_info(str(target.with_suffix('.yaml')), info + [{'Generated by': 'MorSTORM Picasso post-fitting',
                                                          'Pixelsize': pixel, label: settings}])
    return {'path': str(target), 'format': 'picasso', 'pixel_size_nm': pixel}, {
        'output': target.name, 'input_rows': count, 'output_rows': len(locs), 'operations': settings}


def run(pipeline, stage, source, config, output):
    if stage == 'reconstruct':
        return thunderstorm(pipeline, source, config, output, reconstruction=True)
    if stage not in ('pre_drift_postfit', 'postfit'):
        raise ValueError(f'Unsupported localization-table stage: {stage}')
    output = Path(output)
    prefix = stage_prefix(stage)
    p = config.get(stage, {})
    (output/f'{prefix}-source.json').write_text(json.dumps(source,indent=2)+'\n',encoding='utf-8')
    (output/f'{prefix}-settings.json').write_text(json.dumps(p,indent=2)+'\n',encoding='utf-8')
    log = output/f'{prefix}-processing.log'
    log.write_text(f'Starting {stage}\nSettings: '+json.dumps(p,ensure_ascii=False,sort_keys=True)+'\n',encoding='utf-8')
    try:
        updated, metadata = _postfit(pipeline, source, config, output, stage, prefix)
    except Exception as error:
        with log.open('a',encoding='utf-8') as handle:
            handle.write(f'Failed: {type(error).__name__}: {error}\n')
        raise
    statistics = {'stage':stage, **metadata}
    (output/f'{prefix}-statistics.json').write_text(json.dumps(statistics,indent=2)+'\n',encoding='utf-8')
    with log.open('a',encoding='utf-8') as handle:
        handle.write(f'Complete: {metadata["input_rows"]} input rows, {metadata["output_rows"]} output rows\n')
    return updated, metadata


def _postfit(pipeline, source, config, output, section, prefix):
    if cleanup_is_noop(config, section):
        return _passthrough(pipeline, source, config, output, prefix)
    if config['parameter_preset'] == 'Picasso':
        return picasso(pipeline, source, config, output, section=section, prefix=prefix)
    p = {'formula':'', 'duplicates':False, 'duplicate_nm':30,
         'density':False, 'density_nm':100, 'dimensions':'2D', 'neighbors':2,
         'merge':False, 'merge_nm':20, 'dark_frames':1, 'max_frames':0, 'z_weight':.1,
         **config.get(section, {})}
    operations = []
    if p['formula'] and (not isinstance(p['formula'], str) or p['formula'].strip()):
        formula = p['formula']
        if any(char in formula for char in '[]\r\n'):
            raise ValueError('A ThunderSTORM filter expression cannot contain brackets or newlines.')
        operations.append(f'action=filter formula=[{formula}]')
    if p['duplicates']:
        operations.append(f'action=duplicates distformula=[{p["duplicate_nm"]:.17g}]')
    if p['density']:
        operations.append(f'action=density radius={p["density_nm"]:.17g} dimensions={p["dimensions"]} neighbors={p["neighbors"]}')
    if p['merge']:
        operations.append(f'action=merge dist={p["merge_nm"]:.17g} offframes={p["dark_frames"]} '
                          f'framespermolecule={p["max_frames"]} zcoordweight={p["z_weight"]:.17g}')
    with (output/f'{prefix}-processing.log').open('a', encoding='utf-8') as handle:
        handle.write('Native operations: '+json.dumps(operations,ensure_ascii=False)+'\n')
    return thunderstorm(pipeline, source, config, output, operations, prefix=prefix)


if __name__ == '__main__':
    _, stage, source_path, config_path, output_dir = sys.argv
    config = json.loads(Path(config_path).read_text(encoding='utf-8'))
    source = json.loads(Path(source_path).read_text(encoding='utf-8'))
    output = Path(output_dir)
    pipeline = import_module('morstorm.pipeline')
    updated, metadata = run(pipeline, stage, source, config, output)
    (output / f'{stage_prefix(stage)}-result.json').write_text(json.dumps({'input': updated, 'metadata': metadata}), encoding='utf-8')
