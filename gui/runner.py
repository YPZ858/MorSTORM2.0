"""Prepare a GUI job and dispatch it to an existing MorSTORM entry point."""
from copy import deepcopy
import csv
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
from threading import Event, Thread
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

from process_tree import worker_process
import raw_crop
import java_memory


ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / 'results' / 'gui'
PROFILES = ROOT / 'profiles'
A = ROOT / 'MorSTORM-dual'
B = ROOT / 'MorSTORM-B'
ENGINES = ('B Python', 'A Python', 'A MATLAB')
METHODS = {'AIM': 'aim', 'MeanShift': 'meanshift', 'NP-Cloud': 'npcloud', 'RR-NP Cloud': 'rrnpcloud'}
BACKENDS = ('ThunderSTORM', 'Picasso')


@dataclass(frozen=True)
class Profile:
    mode: str
    backend: str
    method: str
    config: dict

    @property
    def source(self):
        path = self.config['input']['path']
        return Path(path) if path else None

    @property
    def period(self):
        drift = self.config['drift']
        return drift['parameters']['meanshift']['nTimeBin'] if self.method == 'meanshift' else drift['segment_frames']


def local_settings():
    path = settings_path()
    settings = read_settings(path)
    for key, variable in (('fiji_dir','MORSTORM_FIJI'),('matlab_executable','MORSTORM_MATLAB'),
                          ('author_root','MORSTORM_THIRD_PARTY'),('b_providers','MORSTORM_B_LOCAL_PROVIDERS')):
        if os.environ.get(variable) and (key != 'fiji_dir' or key not in settings):
            settings[key] = os.environ[variable]
    for key in ('fiji_dir','matlab_executable','author_root','b_providers','python_executable'):
        if settings.get(key):
            settings[key] = str((path.parent/Path(settings[key]).expanduser()).resolve())
    return settings


def settings_path():
    return Path(os.environ.get('MORSTORM_SETTINGS', ROOT/'settings.local.json')).expanduser().resolve()


def read_settings(path):
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else {}


def save_fiji_path(value):
    path = settings_path()
    current = read_settings(path)
    fiji = Path(value.strip().strip('"')).expanduser().resolve() if value.strip() else None
    if fiji is not None and not any((fiji/'jars').glob('ij-*.jar')):
        raise ValueError('Select the Fiji application folder containing jars/ij-*.jar.')
    current['fiji_dir'] = str(fiji) if fiji else ''
    path.parent.mkdir(parents=True, exist_ok=True)
    save_json(path, current)
    return current['fiji_dir']


def load_profile(mode, backend, method):
    if mode not in ('raw', 'cached') or backend not in BACKENDS or method not in METHODS.values():
        raise ValueError('Select a supported input, localization backend and drift method.')
    path = PROFILES / mode / f'{backend.lower()}-{method}.json'
    config = json.loads(path.read_text(encoding='utf-8-sig'))
    for section, key in (('input', 'path'), ('morphology', 'fiji_dir'), ('localization', 'fiji_dir')):
        if config.get(section, {}).get(key):
            config[section][key] = str((path.parent / config[section][key]).resolve())
    official = config['drift']['official']
    official['root'] = str((path.parent / official['root']).resolve())
    settings = local_settings()
    config['java_memory_percent'] = java_memory.validate_percent(settings.get('java_memory_percent',50))
    official['root'] = settings.get('author_root',official['root'])
    official['matlab_executable'] = settings.get('matlab_executable') or shutil.which('matlab') or 'matlab'
    config['morphology']['fiji_dir'] = settings.get('fiji_dir','')
    config['local_b_provider_dir'] = settings.get('b_providers',str(ROOT/'local_backends/b'))
    python = Path(sys.executable)
    if python.name.lower()=='pythonw.exe':
        python = python.with_name('python.exe')
    config['table_python'] = settings.get('python_executable', str(python))
    if mode=='raw':
        if backend=='ThunderSTORM':
            config['localization']['fiji_dir'] = config['morphology']['fiji_dir']
        else:
            config['localization']['python_executable'] = config['table_python']
    return Profile(mode, backend, method, config)


def save_java_memory_percent(value):
    percent = java_memory.validate_percent(value)
    path = settings_path()
    current = read_settings(path)
    current['java_memory_percent'] = percent
    path.parent.mkdir(parents=True, exist_ok=True)
    save_json(path, current)
    return percent


def camera_values(profile):
    if profile.mode == 'cached':
        return {}
    loc = profile.config['localization']
    if profile.backend == 'Picasso':
        return {**loc['camera'], 'box_size': loc['box_size'], 'min_net_gradient': loc['min_net_gradient']}
    return {
        'offset': float(re.search(r'\boffset=([^ ]+)', loc['camera_options']).group(1)),
        'photons2adu': float(re.search(r'\bphotons2adu=([^ ]+)', loc['camera_options']).group(1)),
        'threshold_sigma': float(re.search(r'\bthreshold=([\d.]+)\*std\(Wave.F1\)', loc['analysis_options']).group(1)),
    }


def number(value, label, *, minimum=0, integer=False, inclusive=False):
    try:
        converted = float(value)
    except (ValueError, TypeError) as error:
        raise ValueError(f'{label} must be numeric.') from error
    invalid_range = converted < minimum if inclusive else converted <= minimum
    if not math.isfinite(converted) or invalid_range or (integer and not converted.is_integer()):
        relation = 'at least' if inclusive else 'greater than'
        unit = 'an integer' if integer else 'a number'
        raise ValueError(f'{label} must be {unit} {relation} {minimum:g}.')
    return int(converted) if integer else converted


def parse_camera(profile, values):
    expected = camera_values(profile)
    if set(values) != set(expected):
        raise ValueError('The camera settings do not match the selected localizer.')
    result = {}
    for key, value in values.items():
        result[key] = number(value, key, integer=key == 'box_size',
                             minimum=3 if key == 'box_size' else 0,
                             inclusive=key in ('baseline', 'offset', 'box_size'))
    if 'box_size' in result and result['box_size'] % 2 == 0:
        raise ValueError('The Picasso fitting box must be odd.')
    return result


MODULES = ('localize', 'pre_drift_postfit', 'drift', 'postfit', 'reconstruct', 'morphology')
DEFAULT_MODULES = ('localize', 'drift', 'morphology')
RAW_EXT = {'.tif','.tiff'}
TABLE_EXT = {'.csv','.hdf5','.h5'}
ARTIFACTS = {'drift': ('drift.csv','corrected.csv'),
             'morphology': ('density.tif','labels.tif','morphology.csv','assignments.csv')}


@dataclass(frozen=True)
class Job:
    engine: str
    source: Path
    folder_mode: bool
    modules: tuple
    config: dict
    output: Path


class JobCancelled(Exception):
    pass


def file_timeout_minutes(config):
    """Return a finite, nonnegative per-file limit; zero disables the limit."""
    value = config.get('file_timeout_minutes', 0)
    if isinstance(value, bool):
        raise ValueError('Per-file timeout must be a number at least 0 minutes.')
    minutes = number(value, 'Per-file timeout (minutes)', inclusive=True)
    if not math.isfinite(minutes * 60):
        raise ValueError('Per-file timeout is too large.')
    return minutes


def continue_on_error(config):
    """Ordinary failures stop a batch unless continuation is explicitly enabled."""
    value = config.get('continue_on_error', False)
    if not isinstance(value, bool):
        raise ValueError('Continue on error must be true or false.')
    return value


def folder_skip_completed(config):
    """Reuse verified successful files in folder runs unless explicitly disabled."""
    value = config.get('folder_skip_completed', True)
    if not isinstance(value, bool):
        raise ValueError('Skip completed files must be true or false.')
    return value


class FileDeadline:
    """Combine global cancellation with one file's cooperative time limit."""

    def __init__(self, cancel, minutes):
        self.cancel = cancel
        self.started = monotonic()
        self.limit_seconds = minutes * 60
        self.deadline = self.started + self.limit_seconds if minutes else None

    @property
    def elapsed_seconds(self):
        return max(0, monotonic() - self.started)

    @property
    def timed_out(self):
        return self.deadline is not None and monotonic() >= self.deadline

    def is_set(self):
        return self.cancel.is_set() or self.timed_out

    def wait(self, timeout=None):
        if self.is_set():
            return True
        if self.deadline is not None:
            remaining = max(0, self.deadline - monotonic())
            timeout = remaining if timeout is None else min(timeout, remaining)
        return self.cancel.wait(timeout) or self.is_set()


def make_job(profile, engine, source, folder_mode, modules, output_base, pixel, period, camera, render_pixel):
    modules = tuple(stage for stage in MODULES if stage in modules)
    if not modules or engine not in ENGINES or not source.strip() or not output_base.strip():
        raise ValueError('Select an engine, at least one module, an input and a result directory.')
    raw = 'localize' in modules
    if raw != (profile.mode=='raw'):
        raise ValueError('The profile input mode does not match the selected modules.')
    cfg = configured_profile(profile, modules, pixel, period, camera, render_pixel)
    token = datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:6]
    output = Path(output_base).expanduser().resolve()/f'morstorm-{token}'
    cfg['execution_engine'] = engine
    return Job(engine,Path(source).expanduser().resolve(),folder_mode,modules,cfg,output)


def configured_profile(profile, modules, pixel, period, camera, render_pixel):
    cfg = deepcopy(profile.config)
    cfg['file_timeout_minutes'] = file_timeout_minutes(cfg)
    cfg['continue_on_error'] = continue_on_error(cfg)
    cfg['folder_skip_completed'] = folder_skip_completed(cfg)
    cfg['java_memory_percent'] = java_memory.validate_percent(cfg.get('java_memory_percent',50))
    pixel = number(pixel,'Camera pixel size')
    cfg['input']['pixel_size_nm'] = pixel
    cfg['drift']['pixel_size_nm'] = pixel
    if 'drift' in modules:
        bins = profile.method == 'meanshift'
        period = number(period,'Time bins' if bins else 'Frames per segment',integer=True,minimum=1 if bins else 0)
        if profile.method=='meanshift':
            cfg['drift']['parameters']['meanshift']['nTimeBin'] = period
        else:
            cfg['drift']['segment_frames'] = period
    if 'morphology' in modules:
        from parameters import parse_metrics
        cfg['render']['pixel_size_nm'] = number(render_pixel,'Render pixel size')
        cfg['morphology']['metrics'] = parse_metrics(cfg['morphology'].get('metrics'))
    if 'localize' in modules:
        skip = raw_crop.validate_skip(cfg.get('raw_skip_frames', 0))
        if skip:
            cfg['raw_skip_frames'] = skip
        else:
            cfg.pop('raw_skip_frames', None)
        crop = raw_crop.validate(cfg.get('raw_crop'))
        if crop:
            cfg['raw_crop'] = crop
        else:
            cfg.pop('raw_crop', None)
        loc = cfg['localization']
        loc['pixel_size_nm'] = pixel
        if camera is not None:
            camera = parse_camera(profile,camera)
        if profile.backend=='Picasso' and camera is not None:
            loc['camera'] = {k:camera[k] for k in ('baseline','sensitivity','gain')}
            loc.update(box_size=camera['box_size'],min_net_gradient=camera['min_net_gradient'])
        if profile.backend=='ThunderSTORM':
            if camera is not None:
                for key in ('offset','photons2adu'):
                    loc['camera_options'] = re.sub(rf'\b{key}=[^ ]+',f'{key}={camera[key]:g}',loc['camera_options'])
                loc['analysis_options'] = re.sub(r'\bthreshold=[\d.]+\*std\(Wave.F1\)',
                    f'threshold={camera["threshold_sigma"]:g}*std(Wave.F1)',loc['analysis_options'])
            macro = re.sub(r'(?i)(?<!\S)pixelsize=(?:\[[^\]]*\]|\S+)', '', loc['camera_options']).strip()
            loc['camera_options'] = f'{macro} pixelsize={pixel:.17g}'.strip()
    else:
        cfg.pop('raw_crop', None)
        cfg.pop('raw_skip_frames', None)
    cfg['modules'] = list(modules)
    cfg['parameter_preset'] = profile.backend
    return cfg


def inputs(job):
    valid_ext = RAW_EXT if 'localize' in job.modules else TABLE_EXT
    if {'pre_drift_postfit', 'postfit'}.intersection(job.modules) and 'localize' not in job.modules:
        valid_ext = TABLE_EXT - {'.csv'} if job.config['parameter_preset']=='Picasso' else {'.csv'}
    if job.folder_mode:
        if not job.source.is_dir():
            raise FileNotFoundError(f'Input folder not found: {job.source}')
        paths = sorted((p for p in job.source.iterdir() if p.is_file() and p.suffix.lower() in valid_ext),
                       key=lambda p:(p.name.casefold(),p.name))
        if not paths:
            raise ValueError('The folder contains no matching input files at its top level.')
        return paths
    if not job.source.is_file() or job.source.suffix.lower() not in valid_ext:
        raise ValueError(f'Select an existing input with one of these extensions: {", ".join(sorted(valid_ext))}.')
    return [job.source]


def file_config(job, source, folder):
    config = deepcopy(job.config)
    config['continue_on_error'] = continue_on_error(config)
    pixel = config['input']['pixel_size_nm']
    if 'localize' in job.modules:
        inp = {'kind':'movie','path':str(source),'pixel_size_nm':pixel}
    else:
        inp = {'kind':'localizations','path':str(source),'pixel_size_nm':pixel,
               'format':'csv' if source.suffix.lower()=='.csv' else 'picasso',
               'coordinate_unit':'nm','frame_base':1}
        if inp['format'] == 'csv':
            with source.open(encoding='utf-8-sig', newline='') as handle:
                header = {name.strip().lower(): name.strip() for name in next(csv.reader(handle), [])}
            if {'x [px]', 'y [px]'} <= header.keys():
                # Convert XY only. ThunderSTORM axial positions can already be in nm.
                inp['columns'] = {axis+'_nm': header[f'{axis} [px]'] for axis in 'xy'}
                inp['xy_in_pixels'] = True
    config.update(input=inp, output_dir=str(folder))
    config.pop('java_memory_resolved', None)
    if uses_java(config, job.modules):
        config['java_memory_resolved'] = java_memory.resolve(config.get('java_memory_percent',50))
    return config


def check_dependencies(job):
    cfg = job.config
    project = B if job.engine=='B Python' else A
    if not (project/'python').is_dir():
        raise FileNotFoundError(f'MorSTORM source not found: {project}')
    if job.engine=='A MATLAB' or (job.engine=='A Python' and 'drift' in job.modules):
        official = cfg['drift']['official']
        if not Path(official['matlab_executable']).is_file():
            raise FileNotFoundError('Variant A needs its configured MATLAB executable.')
        if 'drift' in job.modules and not Path(official['root']).is_dir():
            raise FileNotFoundError('Variant A drift needs the pinned author source directory.')
    if job.engine=='B Python' and 'drift' in job.modules and cfg['drift']['method']!='meanshift':
        name = 'aim' if cfg['drift']['method']=='aim' else 'npcloud'
        if not (Path(cfg['local_b_provider_dir'])/f'{name}.py').is_file():
            raise FileNotFoundError(f'B {name} needs a local provider. See docs/LOCAL_PROVIDERS.md or select A.')

    def fiji_check(settings, morphology):
        if not settings.get('fiji_dir'):
            raise ValueError('Enter your Fiji application folder in the Fiji path field.')
        fiji = Path(settings['fiji_dir'])
        plugin = 'MorphoLibJ_*.jar' if morphology else '*Thunder*STORM*.jar'
        found_plugin = any(fiji.rglob(plugin)) if morphology else any(
            re.search(r'thunder.*storm', jar.name, re.I) for jar in (fiji/'plugins').glob('*.jar'))
        if not any((fiji/'jars').glob('ij-*.jar')) or not found_plugin:
            raise FileNotFoundError(f'Fiji or {plugin} is missing: {fiji}')
        if not (project/'shared/morstorm-morphology.jar').is_file():
            raise FileNotFoundError(f'MorSTORM Java bridge is missing: {project}')
        explicit = settings.get('java_executable')
        found = Path(explicit).is_file() or shutil.which(explicit) if explicit else (
            any((fiji/'java').glob('**/bin/java.exe' if os.name == 'nt' else '**/bin/java')) or shutil.which('java'))
        if not found:
            raise FileNotFoundError(f'Java is missing for {fiji}.')

    if 'morphology' in job.modules:
        fiji_check(cfg['morphology'],True)
    from table_stages import cleanup_is_noop
    cleanup = {stage for stage in ('pre_drift_postfit','postfit')
               if stage in job.modules and not cleanup_is_noop(cfg,stage)}
    if 'reconstruct' in job.modules or (cleanup and cfg['parameter_preset']=='ThunderSTORM'):
        fiji_check(cfg['morphology'], False)
    if cleanup and cfg['parameter_preset']=='Picasso' and job.engine!='A MATLAB':
        from importlib.util import find_spec
        if find_spec('picasso') is None:
            raise ImportError('Picasso is missing in this Python environment.')
    if job.engine=='A MATLAB' and {'pre_drift_postfit','drift','postfit','reconstruct'}.intersection(job.modules):
        if not Path(cfg['table_python']).is_file():
            raise FileNotFoundError('The configured Python executable for localization tables is missing.')
    if 'localize' in job.modules:
        loc = cfg['localization']
        if loc['backend']=='thunderstorm':
            fiji_check(loc,False)
        elif job.engine=='A MATLAB':
            if not Path(loc['python_executable']).is_file():
                raise FileNotFoundError('The configured Picasso Python executable is missing.')
        else:
            from importlib.util import find_spec
            if find_spec('picasso') is None:
                raise ImportError('Picasso is missing in this Python environment.')


def check_picasso_parts(source):
    """Avoid silently joining TIFF parts and processing them again in folder mode."""
    name = source.name
    suffix = '.ome.tif' if name.lower().endswith('.ome.tif') else '.tif' if 'NDTiffStack' in name else None
    if not suffix:
        return
    base = name[:-len(suffix)]
    part = re.fullmatch(r'(.+)_\d+',base)
    names = [p.name for p in source.parent.iterdir() if p.is_file()]
    companion = re.compile(re.escape(base)+r'_\d+'+re.escape(suffix)+r'$',re.IGNORECASE)
    if any(companion.fullmatch(n) for n in names) or (part and (part[1]+suffix).casefold() in {n.casefold() for n in names}):
        raise ValueError('Picasso split TIFF series detected. Export each acquisition as one TIFF stack before using this workspace.')


def inspect_input(config):
    import numpy as np
    source = Path(config['input']['path'])
    occupied = None
    if 'localize' in config['modules']:
        import tifffile
        if config['localization']['backend']=='picasso':
            check_picasso_parts(source)
        with tifffile.TiffFile(source) as tif:
            series = raw_crop.movie_series(tif)
            frame_count = int(series.shape[0]) if series.axes in raw_crop.STACK_AXES else 1
            skipped = raw_crop.validate_skip(config.get('raw_skip_frames', 0))
            if skipped >= frame_count:
                raise ValueError(f'Skipping {skipped} frames leaves no input frames (stack: {frame_count}).')
            frame_count -= skipped
    else:
        if str(B/'python') not in sys.path:
            sys.path.insert(0,str(B/'python'))
        from morstorm_b.io import read_localizations
        table = read_localizations(source,config['input']).table
        frame_count = int(table.frame.max())
        if 'drift' in config['modules']:
            occupied = np.sort(table.frame.unique())
    if 'drift' not in config['modules']:
        return frame_count
    # Cleanup can change the first/last observed frame and occupied bins.
    # Author routines validate the final retained timeline after cleanup.
    if 'pre_drift_postfit' in config['modules']:
        return frame_count
    if occupied is not None and occupied[0]!=1:
        raise ValueError('Drift correction requires the first localized frame to be frame 1.')

    drift = config['drift']
    method,segment = drift['method'],drift['segment_frames']
    if method=='meanshift':
        bins = drift['parameters']['meanshift']['nTimeBin']
        if not 2<=bins<=frame_count:
            raise ValueError(f'MeanShift time bins must be between 2 and {frame_count}.')
        width = frame_count//bins
        starts = np.floor(1+np.arange(bins)*(frame_count-width)/(bins-1)+.5).astype(int)
        stops = starts+width
    else:
        if method=='aim':
            count,remainder = divmod(frame_count,segment)
            if remainder or count<2:
                raise ValueError(f'AIM needs at least two complete segments. {frame_count} frames are incompatible with {segment} frames per segment.')
        else:
            count = math.floor((frame_count-1)/segment+.5)
            centers = math.floor((frame_count-(segment+1)/2)/segment)+1
            fold = drift['parameters']['npcloud']['ReSampleFold']
            if count<2 or count!=centers or math.floor(count/fold+.5)<1:
                raise ValueError(f'NP-Cloud segment or resampling limits are unmet: {frame_count} frames, {segment} frames per segment, fold {fold}.')
        starts = 1+np.arange(count)*segment
        stops = starts+segment
    if occupied is not None:
        empty = np.flatnonzero(np.searchsorted(occupied,starts)==np.searchsorted(occupied,stops))
        if len(empty):
            raise ValueError(f'Segment {int(empty[0])+1} contains no localizations.')
    return frame_count


def uses_java(config, modules):
    from table_stages import cleanup_is_noop
    native_ts_cleanup = any(stage in modules and not cleanup_is_noop(config,stage)
                            for stage in ('pre_drift_postfit','postfit'))
    return ('morphology' in modules or 'reconstruct' in modules or
            ('localize' in modules or native_ts_cleanup) and config['parameter_preset']=='ThunderSTORM')


def command(job, config_path):
    env = os.environ.copy()
    env.update(PYTHONUTF8='1',PYTHONUNBUFFERED='1')
    if not env.get('NUMBA_CACHE_DIR'):
        # Installed packages may be read-only. Reuse one writable cache across
        # files and runs instead of compiling into package directories.
        cache = job.output.parent/'.morstorm-numba-cache'
        cache.mkdir(parents=True, exist_ok=True)
        env['NUMBA_CACHE_DIR'] = str(cache)
    project = B if job.engine=='B Python' else A
    env['PYTHONPATH'] = os.pathsep.join(filter(None,(str(project/'python'),env.get('PYTHONPATH'))))
    if job.engine=='B Python':
        env['MORSTORM_B_LOCAL_PROVIDERS'] = job.config['local_b_provider_dir']
    if uses_java(job.config, job.modules):
        original = env
        env = java_memory.apply(env, job.config.get('java_memory_percent',50))
        if job.engine=='A MATLAB':
            # Apply the ceiling to external Fiji/Python children, preserving
            # MATLAB's own JVM startup environment and its native heap budget.
            env['MORSTORM_CHILD_JAVA_MEMORY'] = '1'
            for key in ('JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS'):
                env['MORSTORM_CHILD_'+key] = env.get(key,'')
                if key in original:
                    env[key] = original[key]
                else:
                    env.pop(key,None)
    gui = Path(__file__).resolve().parent
    if job.engine=='A MATLAB':
        env.update(MORSTORM_GUI_CONFIG=str(config_path),MORSTORM_GUI_MATLAB=str(A/'matlab'),MORSTORM_GUI_CODE=str(gui))
        expr = "addpath(getenv('MORSTORM_GUI_MATLAB')); addpath(getenv('MORSTORM_GUI_CODE')); morstorm_gui_stages(getenv('MORSTORM_GUI_CONFIG'));"
        return [job.config['drift']['official']['matlab_executable'],'-batch',expr],env
    python = Path(sys.executable)
    if python.name.lower()=='pythonw.exe':
        python = python.with_name('python.exe')
    package = 'morstorm_b' if job.engine=='B Python' else 'morstorm'
    return [str(python),'-u',str(gui/'worker.py'),package,str(config_path)],env


def save_json(path, value):
    temporary = path.with_name(f'.{path.name}.{uuid4().hex}.tmp')
    try:
        temporary.write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def fingerprint(source, cancel):
    digest = sha256()
    with source.open('rb') as file:
        for block in iter(lambda:file.read(1024*1024),b''):
            if cancel.is_set():
                raise JobCancelled()
            digest.update(block)
    return digest.hexdigest()


def run_item(job, source, folder, notify, cancel):
    """Keep generated input TIFFs only for the lifetime of this file's worker."""
    from run_records import save_parameters
    working = (TemporaryDirectory(prefix='morstorm-raw-')
               if 'raw_crop' in job.config or job.config.get('raw_skip_frames', 0) else None)
    result = config = None
    try:
        result, config = _run_item(job, source, folder, notify, cancel,
                                   Path(working.name) if working else None)
    finally:
        # _run_item has left worker_process before we get here, including when
        # cancelled or timed out. Windows readers must exit before TIFF deletion.
        if working is not None:
            original_error = sys.exc_info()[0] is not None
            cleanup_error = None
            # Windows may briefly retain a file handle after terminating the
            # worker tree. Retry only this known temporary directory, for 1.5 s.
            for delay in (0, .1, .2, .4, .8):
                if delay:
                    sleep(delay)
                try:
                    working.cleanup()
                    cleanup_error = None
                    break
                except OSError as error:
                    cleanup_error = error
            retained = Path(working.name).exists()
            if not retained:
                cleanup_error = None
            cleanup = {'storage': 'temporary', 'directory': working.name,
                       'retained': retained,
                       'cleanup_status': 'failed' if retained else 'removed'}
            if cleanup_error is not None:
                cleanup['error'] = str(cleanup_error)
            try:
                save_json(folder/'raw-working-file.json', cleanup)
                config_path = folder/'run-config.json'
                if config is None and config_path.is_file():
                    config = json.loads(config_path.read_text(encoding='utf-8-sig'))
                if config is not None and 'crop_applied' in config:
                    config['crop_applied'].update(working_tiff_temporary=True,
                                                 working_tiff_retained=retained,
                                                 working_tiff_cleanup_status=cleanup['cleanup_status'])
                    save_json(config_path, config)
                    save_parameters(folder, config)
                    if result is not None:
                        result['raw_crop'] = config['crop_applied']
            except Exception as error:
                # A full/unwritable result disk must not hide the actual worker
                # error or turn cancellation into an unrelated metadata failure.
                if not original_error:
                    raise
                notify('log', f'Could not record temporary raw TIFF cleanup: {error}\n')
            if cleanup_error is not None:
                notify('log', f'Temporary raw TIFF cleanup failed: {cleanup_error}\n')
                if not original_error:
                    raise RuntimeError(f'Temporary raw TIFF cleanup failed: {cleanup_error}') from cleanup_error
    # Parameter snapshots now describe the removed working input. Record their
    # final checksums so later folder resumes do not require a disposable TIFF.
    from result_artifacts import completion_record
    inventory = completion_record(folder, config, result,
                                  fingerprint=lambda path:fingerprint(path,cancel))
    return {**result, **inventory}


def _run_item(job, source, folder, notify, cancel, working_dir=None):
    from run_records import save_object_map, save_parameters
    if cancel.is_set():
        raise JobCancelled()
    config = file_config(job,source,folder)
    if cancel.is_set():
        raise JobCancelled()
    config_path = folder/'run-config.json'
    save_json(config_path,config)
    save_parameters(folder, config)
    if cancel.is_set():
        raise JobCancelled()
    frames = inspect_input(config)
    # Inspection can include a complete table read. Check before doing any more
    # work if that blocking read has already consumed this file's time budget.
    if cancel.is_set():
        raise JobCancelled()
    notify('inspection',frames)
    cached = getattr(cancel,'fingerprints',{}).get(str(source.resolve()))
    observed = source.stat()
    source_hash = (cached[2] if cached and cached[:2] == (observed.st_size,observed.st_mtime_ns)
                   else fingerprint(source, cancel))
    if cancel.is_set():
        raise JobCancelled()
    if 'raw_crop' in config or config.get('raw_skip_frames', 0):
        notify('stage', 'crop')
        working = working_dir/('raw-cropped.tif' if 'raw_crop' in config else 'raw-trimmed.tif')
        applied = raw_crop.crop_tiff(source, working, config.get('raw_crop'), cancel.is_set,
                                     config['input']['pixel_size_nm'], config.get('raw_skip_frames', 0))
        if applied is None or cancel.is_set():
            raise JobCancelled()
        config['crop_applied'] = applied
        applied.update(working_tiff_temporary=True, working_tiff_retained=None,
                       working_tiff_cleanup_status='pending')
        save_json(config_path, config)
        save_parameters(folder, config)
        notify('crop', applied)
    if cancel.is_set():
        raise JobCancelled()
    args,env = command(job,config_path)
    if cancel.is_set():
        raise JobCancelled()
    python = Path(sys.executable)
    if python.name.lower() == 'pythonw.exe':
        python = python.with_name('python.exe')
    launcher = Path(__file__).with_name('launch_worker.py')
    last = ''
    with (folder/'console.log').open('w',encoding='utf-8') as log:
        if config.get('java_memory_resolved'):
            memory_line = 'Java heap: ' + java_memory.summary(config['java_memory_resolved']) + '\n'
            log.write(memory_line)
            log.flush()
            notify('log',memory_line)
        with worker_process([str(python), str(launcher), *args], env) as (child, stop):
            def read_console():
                nonlocal last
                for line in child.stdout:
                    log.write(line)
                    log.flush()
                    if line.startswith('::morstorm-stage::'):
                        notify('stage',line.strip().split('::')[-1])
                    elif line.startswith('::morstorm-progress::'):
                        try:
                            notify('progress',json.loads(line[len('::morstorm-progress::'):]))
                        except (TypeError,ValueError):
                            notify('log',line)
                    else:
                        notify('log',line)
                        if line.strip():
                            last = line.strip()

            reader = Thread(target=read_console, daemon=True)
            reader.start()
            while child.poll() is None or reader.is_alive():
                if cancel.wait(.15):
                    stop()
                    break
            code = child.wait()
            reader.join()
    if cancel.is_set():
        raise JobCancelled()
    if code:
        raise RuntimeError(f'Exit code {code}. {last}')
    result = json.loads((folder/'stage-result.json').read_text(encoding='utf-8-sig'))
    if 'crop_applied' in config:
        result['raw_crop'] = config['crop_applied']
    if config.get('camera_reference'):
        result['camera_reference'] = config['camera_reference']
    if config.get('java_memory_resolved'):
        result['java_memory_percent'] = config['java_memory_percent']
        result['java_memory_resolved'] = config['java_memory_resolved']
    required = [name for stage in job.modules for name in ARTIFACTS.get(stage,())]
    if 'localize' in job.modules:
        required.append(result['localization']['output'])
    required.extend(result[stage]['output'] for stage in ('pre_drift_postfit','postfit','reconstruct') if stage in job.modules)
    required.extend(str(Path(name).with_suffix('.yaml')) for name in required.copy() if Path(name).suffix.lower() in ('.h5','.hdf5'))
    if any(not (folder/name).is_file() for name in required):
        raise RuntimeError('The selected modules did not produce all expected artifacts.')
    save_object_map(folder, result)
    if cancel.is_set():
        raise JobCancelled()
    return {**result,'input_sha256':source_hash}, config


def run(job, notify, cancel=None):
    """Run each file in isolation and save a progress ledger in the job folder."""
    cancel = cancel if cancel is not None else Event()
    try:
        timeout = file_timeout_minutes(job.config)
        continue_errors = continue_on_error(job.config)
        reuse_completed = job.folder_mode and folder_skip_completed(job.config)
        paths = inputs(job)
        job.output.mkdir(parents=True,exist_ok=False)
        from run_records import save_parameters
        from resume_state import ResumeIndex, ResumeCancelled, scientific_signature, source_identity
        from result_artifacts import completion_record, validate_artifacts
        save_parameters(job.output, {**job.config, 'continue_on_error':continue_errors,
                                    'input': {**job.config['input'], 'path': str(job.source)},
                                    'output_dir': str(job.output), 'input_mode': 'folder' if job.folder_mode else 'file'})
        report = {'engine':job.engine,'modules':list(job.modules),'input':str(job.source),
                  'input_mode':'folder' if job.folder_mode else 'file','status':'running','total':len(paths),
                  'file_timeout_minutes':timeout,'continue_on_error':continue_errors,
                  'folder_skip_completed':folder_skip_completed(job.config),
                  'stopped_on_error':False,'files':[]}
        report_path = job.output/'batch-report.json'
        save_json(report_path,report)
        notify('batch_start',len(paths))
        control = None
        def hash_file(path):
            if control.is_set():
                raise JobCancelled()
            path = Path(path)
            before = path.stat()
            cached = control.fingerprints.get(str(path.resolve()))
            if cached and cached[:2] == (before.st_size,before.st_mtime_ns):
                return cached[2]
            if path.resolve() == source.resolve():
                notify('resume_hash',{'source':str(path),'bytes':before.st_size})
            digest = fingerprint(path,control)
            after = path.stat()
            if (before.st_size,before.st_mtime_ns) != (after.st_size,after.st_mtime_ns):
                raise ValueError('The file changed while checking its checksum.')
            control.fingerprints[str(path.resolve())] = (after.st_size,after.st_mtime_ns,digest)
            return digest
        def valid_saved(folder,config,result,manifest):
            if control.is_set():
                raise JobCancelled()
            return validate_artifacts(folder,config,result,manifest,fingerprint=hash_file)
        try:
            resume_index = ResumeIndex(job.output.parent,exclude_batch=job.output,
                                       validate_artifacts=valid_saved,cancelled=cancel.is_set) if reuse_completed else None
        except ResumeCancelled:
            resume_index = None
        dependencies_checked = False
        for index,source in enumerate(paths,1):
            if cancel.is_set():
                break
            stem = re.sub(r'[^\w.-]+','_',source.stem).strip('._')[:56] or 'input'
            folder = job.output/f'{index:03d}-{stem}'
            folder.mkdir()
            item = {'source':str(source),'output':folder.name,'status':'running',
                    'file_timeout_minutes':timeout,'elapsed_seconds':0.0}
            report['files'].append(item)
            save_json(report_path,report)
            notify('file',(index,len(paths),source.name,folder))
            control = FileDeadline(cancel, timeout)
            control.fingerprints = {}
            result = None
            try:
                current_identity = source_identity(source)
                config = file_config(job,source,folder)
                signature = scientific_signature(config,job.engine,job.modules)
                previous = None
                if reuse_completed:
                    notify('stage','resume')
                    previous = resume_index.find(source,config,job.engine,job.modules,
                                                 fingerprint=hash_file,cancelled=control.is_set)
                if source_identity(source) != current_identity:
                    raise RuntimeError('The input changed while checking saved results; retry when acquisition is complete.')
                if previous is not None:
                    original = Path(previous['folder'])
                    records = previous['manifest'].get('resume_artifacts')
                    inventory = ({'resume_artifacts':records} if records else
                                 completion_record(original,previous['config'],previous['result'],fingerprint=hash_file))
                    if control.is_set():
                        raise JobCancelled()
                    save_json(folder/'run-config.json',config)
                    save_parameters(folder,config)
                    result = {**previous['result'],**inventory,
                              'input_sha256':previous['manifest'].get('input_sha256')}
                    item.update(status='skipped_complete',reused_from=str(original),
                                localizations=result['localizations'],last_frame=result['last_frame'])
                else:
                    if not dependencies_checked:
                        check_dependencies(job)
                        dependencies_checked = True
                    result = run_item(job,source,folder,notify,control)
                    if control.is_set():
                        raise JobCancelled()
                    item.update(status='complete',localizations=result['localizations'],last_frame=result['last_frame'])
                if source_identity(source) != current_identity:
                    raise RuntimeError('The input or its YAML changed during processing; the result cannot be reused.')
                if control.is_set():
                    raise JobCancelled()
                item.update(source_stat=current_identity,resume_signature=signature)
                if previous is not None:
                    notify('reuse',{'output':str(original),'source':str(source)})
            except ResumeCancelled:
                item.update(status='cancelled' if cancel.is_set() or not control.timed_out else 'timed_out')
            except JobCancelled:
                # Global cancellation always wins, including a click arriving
                # in the same polling interval as the per-file deadline.
                item.update(status='cancelled' if cancel.is_set() or not control.timed_out else 'timed_out')
            except Exception as error:
                if cancel.is_set():
                    item.update(status='cancelled')
                elif control.timed_out:
                    item.update(status='timed_out')
                else:
                    item.update(status='failed',error=str(error))
            item['elapsed_seconds'] = control.elapsed_seconds
            if item['status'] == 'timed_out':
                item['error'] = (f'Per-file timeout reached ({control.limit_seconds:g} seconds; '
                                 f'elapsed {item["elapsed_seconds"]:.3f} seconds).')
            if item['status'] == 'failed':
                with (folder/'console.log').open('a', encoding='utf-8') as log:
                    log.write(f'\n[MorSTORM] Failed: {item["error"]}\n')
            manifest = {**((result or {}) if item['status'] in ('complete','skipped_complete') else {}), **item,
                        'modules':list(job.modules),'engine':job.engine}
            save_json(folder/'manifest.json',manifest)
            save_json(report_path,report)
            notify('file_done',item.copy())
            if item['status'] == 'failed' and not continue_errors:
                report['stopped_on_error'] = True
                break
        report['completed'] = sum(item['status']=='complete' for item in report['files'])
        report['skipped'] = sum(item['status']=='skipped_complete' for item in report['files'])
        report['failed'] = sum(item['status']=='failed' for item in report['files'])
        report['timed_out'] = sum(item['status']=='timed_out' for item in report['files'])
        report['cancelled'] = sum(item['status']=='cancelled' for item in report['files'])
        report['unstarted'] = len(paths)-len(report['files'])
        cancelled = cancel.is_set() or report['cancelled'] > 0
        report['stopped_on_error'] = report['stopped_on_error'] and not cancelled
        report['status'] = ('cancelled' if cancelled else
                            'stopped_on_error' if report['stopped_on_error'] else
                            'completed_with_failures' if report['failed'] or report['timed_out'] else 'complete')
        save_json(report_path,report)
        notify('complete',report)
    except Exception as error:
        notify('error',str(error))
