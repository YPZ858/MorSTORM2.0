"""Read-only discovery of verified completed files in sibling GUI run folders.

The runner owns new run folders and skip manifests. This module never modifies
historical results, and it never treats a failed/interrupted run as reusable.
"""
from copy import deepcopy
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re


class ResumeCancelled(InterruptedError):
    """History scanning or validation was cancelled by the caller."""


def _check(cancelled):
    if cancelled is not None and cancelled():
        raise ResumeCancelled('Completed-file lookup cancelled.')


def canonical_path(path):
    return os.path.normcase(str(Path(path).expanduser().resolve()))


def _hash(path):
    digest = sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda:handle.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _stat(path):
    stat = Path(path).stat()
    if not Path(path).is_file():
        raise ValueError('The resume input must be a file.')
    return {'path':canonical_path(path), 'size_bytes':stat.st_size, 'mtime_ns':stat.st_mtime_ns}


def source_identity(source):
    """Capture the primary input stat and, for HDF5, its complete YAML identity."""
    source = Path(source)
    result = _stat(source)
    if source.suffix.lower() in ('.h5', '.hdf5'):
        sidecar = source.with_suffix('.yaml')
        result['yaml'] = {**_stat(sidecar), 'sha256':_hash(sidecar)}
    return result


_RUNTIME_KEYS = frozenset((
    'output_dir', 'execution_engine', 'modules', 'input_mode',
    'file_timeout_minutes', 'continue_on_error', 'folder_skip_completed',
    'java_memory_percent', 'java_memory_resolved',
    'camera_reference', 'crop_applied', 'local_b_provider_dir', 'table_python',
    'snapshot_written_utc', 'parameter_details', 'source_stat', 'input_sha256',
    'resume_signature', 'resume_artifacts', 'reused_from', '_run_dir', '_progress',
))


def scientific_signature(config, engine=None, modules=None):
    """Compare active scientific settings, retaining unknown settings conservatively.

    Executable locations and operational budgets do not alter an already
    completed result. Camera values, input units, crop, trimming, selected
    algorithms and measurement settings remain part of the signature.
    """
    if not isinstance(config, dict):
        raise ValueError('Resume settings must be a JSON object.')
    engine = config.get('execution_engine') if engine is None else engine
    modules = config.get('modules') if modules is None else modules
    if not isinstance(engine, str) or not engine or not isinstance(modules, (list, tuple)):
        raise ValueError('Resume comparison requires an engine and ordered module list.')
    cleaned = {key:deepcopy(value) for key,value in config.items() if key not in _RUNTIME_KEYS}
    active = set(modules)
    inp = cleaned.get('input')
    if isinstance(inp, dict):
        inp.pop('path', None)
    # Known inactive panels do not affect this run; unknown top-level settings do.
    sections = {'pre_drift_postfit':'pre_drift_postfit', 'postfit':'postfit',
                'reconstruction':'reconstruct', 'drift':'drift',
                'render':'morphology', 'morphology':'morphology'}
    for section, stage in sections.items():
        if stage not in active:
            cleaned.pop(section, None)
    if 'localize' not in active:
        cleaned.pop('raw_crop', None)
        cleaned.pop('raw_skip_frames', None)
        if not active.intersection(('pre_drift_postfit','postfit','reconstruct')):
            cleaned.pop('localization', None)
    for section in ('localization', 'morphology'):
        value = cleaned.get(section)
        if isinstance(value, dict):
            for key in ('fiji_dir', 'python_executable', 'java_executable', 'timeout_seconds'):
                value.pop(key, None)
    drift = cleaned.get('drift')
    if isinstance(drift, dict):
        drift.pop('_run_dir', None)
        drift.pop('_progress', None)
        official = drift.get('official')
        if isinstance(official, dict):
            for key in ('root', 'matlab_executable', 'timeout_seconds'):
                official.pop(key, None)
            if not official:
                drift.pop('official', None)
    payload = {'engine':engine, 'modules':list(modules), 'config':cleaned}
    try:
        encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'),
                             ensure_ascii=False, allow_nan=False).encode('utf-8')
    except (TypeError, ValueError) as error:
        raise ValueError('Resume settings must contain finite JSON values.') from error
    return sha256(encoded).hexdigest()


def _read(path):
    path = Path(path)
    if path.is_symlink() or path.stat().st_size > 16*1024*1024:
        raise ValueError('Invalid resume metadata file.')
    value = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError('Resume metadata must be an object.')
    return value


def _inside(path, parent):
    try:
        Path(path).resolve().relative_to(parent)
    except (OSError, ValueError, RuntimeError):
        return False
    return True


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-fA-F]{64}', value) is not None


def _identity_valid(value):
    if not isinstance(value, dict) or not isinstance(value.get('path'), str):
        return False
    for key in ('size_bytes', 'mtime_ns'):
        if isinstance(value.get(key), bool) or not isinstance(value.get(key), int) or value[key] < 0:
            return False
    return True


def _counts_valid(result, manifest):
    for key, minimum in (('localizations', 0), ('last_frame', 1)):
        value = result.get(key)
        try:
            valid = (not isinstance(value, bool) and isinstance(value, (int, float))
                     and math.isfinite(value) and value >= minimum and int(value) == value
                     and not isinstance(manifest.get(key), bool) and manifest.get(key) == value)
        except (OverflowError, TypeError, ValueError):
            valid = False
        if not valid:
            return False
    return True


class ResumeIndex:
    """Index only two directory levels below the selected result parent.

    ``validate_artifacts(folder, config, result, manifest)`` must be supplied
    before a history entry can be reused. Missing or invalid evidence fails
    closed and the caller can run that file normally.
    """
    def __init__(self, output_parent, exclude_batch=None, validate_artifacts=None, cancelled=None):
        self.parent = Path(output_parent).expanduser().resolve()
        self.exclude = Path(exclude_batch).resolve() if exclude_batch is not None else None
        self.validate_artifacts = validate_artifacts
        self.cancelled = cancelled
        self.entries = {}
        _check(cancelled)
        if not self.parent.is_dir():
            return
        for batch in self.parent.iterdir():
            _check(cancelled)
            if (batch.name.startswith('.') or batch.is_symlink() or not batch.is_dir()
                    or not _inside(batch, self.parent)
                    or (self.exclude is not None and batch.resolve() == self.exclude)):
                continue
            try:
                children = list(batch.iterdir())
            except OSError:
                continue
            for folder in children:
                _check(cancelled)
                if folder.is_symlink() or not folder.is_dir() or not _inside(folder, self.parent):
                    continue
                path = folder/'manifest.json'
                try:
                    record = _read(path)
                    source = record.get('source')
                    if (record.get('status') not in ('complete', 'skipped_complete')
                            or not isinstance(source, str) or not Path(source).is_absolute()):
                        continue
                    self.entries.setdefault(canonical_path(source), []).append(
                        (path.stat().st_mtime_ns, folder, record))
                except (OSError, ValueError, TypeError):
                    continue
        for entries in self.entries.values():
            entries.sort(key=lambda item:item[0], reverse=True)

    def find(self, source, config, engine=None, modules=None, fingerprint=None, cancelled=None):
        """Return the original verified result and proof, or ``None``.

        Legacy TIFF/CSV records need their recorded full source checksum to be
        checked once. Skip aliases cache that verification without changing the
        old run. Legacy HDF5 records without a YAML identity cannot be reused.
        Caller fingerprint exceptions (including cancellation) propagate.
        """
        cancelled = self.cancelled if cancelled is None else cancelled
        _check(cancelled)
        if self.validate_artifacts is None:
            return None
        engine = config.get('execution_engine') if engine is None else engine
        modules = config.get('modules') if modules is None else modules
        signature = scientific_signature(config, engine, modules)
        try:
            current = source_identity(source)
        except (OSError, ValueError):
            return None
        key = current['path']
        for _, folder, indexed in self.entries.get(key, ()):
            _check(cancelled)
            try:
                record = _read(folder/'manifest.json')
                original = folder
                if record.get('status') == 'skipped_complete':
                    reference = record.get('reused_from')
                    if not isinstance(reference, str) or not Path(reference).is_absolute():
                        continue
                    original = Path(reference)
                    if original.is_symlink() or not _inside(original, self.parent):
                        continue
                    original = original.resolve()
                if not _inside(original, self.parent):
                    continue
                manifest = _read(original/'manifest.json')
                if (manifest.get('status') != 'complete' or not _digest(manifest.get('input_sha256'))
                        or manifest.get('engine') != engine or manifest.get('modules') != list(modules)
                        or canonical_path(manifest.get('source', '')) != key
                        or canonical_path(record.get('source', '')) != key):
                    continue
                old_config = _read(original/'run-config.json')
                result = _read(original/'stage-result.json')
                if (old_config.get('execution_engine') != engine or old_config.get('modules') != list(modules)
                        or canonical_path(old_config.get('input', {}).get('path', '')) != key
                        or scientific_signature(old_config, engine, modules) != signature
                        or not _counts_valid(result, manifest)):
                    continue
                effective = deepcopy(manifest)
                if record.get('status') == 'skipped_complete':
                    alias_config = _read(folder/'run-config.json')
                    if (alias_config.get('execution_engine') != engine
                            or alias_config.get('modules') != list(modules)
                            or canonical_path(alias_config.get('input', {}).get('path', '')) != key
                            or scientific_signature(alias_config, engine, modules) != signature):
                        continue
                    for field in ('source_stat', 'resume_artifacts'):
                        if field in record:
                            effective[field] = deepcopy(record[field])
                if not self.validate_artifacts(original, old_config, result, effective):
                    continue
                _check(cancelled)
                previous = effective.get('source_stat')
                if previous is not None and not _identity_valid(previous):
                    continue
                if previous == current:
                    source_matches = True
                else:
                    # A historical sidecar was not covered by input_sha256.
                    if 'yaml' in current:
                        old_yaml = previous.get('yaml') if isinstance(previous, dict) else None
                        if (not _identity_valid(old_yaml) or not _digest(old_yaml.get('sha256'))
                                or old_yaml['sha256'].lower() != current['yaml']['sha256'].lower()
                                or canonical_path(old_yaml['path']) != current['yaml']['path']):
                            continue
                    if fingerprint is None:
                        continue
                    actual = fingerprint(Path(source))
                    _check(cancelled)
                    source_matches = _digest(actual) and actual.lower() == manifest['input_sha256'].lower()
                if not source_matches:
                    continue
                _check(cancelled)
                if source_identity(source) != current:
                    return None
                return {'folder':str(original), 'config':old_config, 'result':result, 'manifest':effective,
                        'source_stat':current, 'resume_signature':signature}
            except ResumeCancelled:
                raise
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                continue
        return None
