"""Shared parameter fields and portable presets for the desktop workspace."""
from copy import deepcopy
from dataclasses import dataclass, replace
import csv
import json
import math
import re
from pathlib import Path

import runner
import raw_crop
import thunderstorm_options as ts

with (runner.B/'shared/morphology-metrics.tsv').open(encoding='utf-8', newline='') as stream:
    METRICS = tuple(csv.DictReader(stream, delimiter='\t'))
METRIC_DEFAULTS = [item['key'] for item in METRICS if item['default'] == '1']


def parse_metrics(value):
    if value is None:
        return METRIC_DEFAULTS.copy()
    if (not isinstance(value, list) or not all(isinstance(key, str) for key in value)
            or len(set(value)) != len(value) or set(value)-{item['key'] for item in METRICS}):
        raise ValueError('Choose distinct MorphoLibJ 2D measurements from the list.')
    return value.copy()


@dataclass(frozen=True)
class Field:
    key: str
    en: str
    zh: str
    unit: str = '—'
    kind: str = 'positive'
    optional: bool = False

    @property
    def choices(self):
        return CHOICES.get(self.kind, ())


CHOICES = {'bool': ('false', 'true'), 'flag': ('0', '1'), 'fit': ('sigma', 'sigmaxy'),
           'interp': ('linear', 'nearest', 'pchip', 'spline'), 'connect': ('4', '8'),
           'dimensions': ('2D', '3D'), 'renderer': ('Histograms', 'Averaged shifted histograms')}
CHOICES.update(ts_filter=tuple(ts.FILTERS), ts_detector=tuple(ts.DETECTORS), ts_estimator=tuple(ts.ESTIMATORS),
               ts_method=('Least squares', 'Weighted Least squares', 'Maximum likelihood'),
               ts_connect=('4-neighbourhood','8-neighbourhood'), ts_pattern=('box','cross'),
               ts_renderer=tuple(ts.RENDERERS))
PIXEL = Field('camera_pixel', 'Camera pixel size', '相机像素大小', 'nm/px')
SEGMENT = Field('segment_frames', 'Frames per segment', '每段帧数', 'frames / 帧', 'int')
RENDER = Field('render_pixel', 'Render pixel size', '渲染像素大小', 'nm/px')

PICASSO_CAMERA = (
    Field('baseline', 'Camera baseline', '相机基线', 'ADU', 'nonnegative'),
    Field('sensitivity', 'Sensitivity', '相机灵敏度', 'e⁻/ADU'),
    Field('gain', 'Gain', '增益', '×'),
)
PICASSO_FIT = (
    Field('box_size', 'Fitting box side', '拟合框边长', 'px', 'odd'),
    Field('min_net_gradient', 'Minimum net gradient', '最小净梯度', 'ADU', 'nonnegative'),
    Field('fit_eps', 'Fit convergence tolerance', '拟合收敛容差'),
    Field('fit_max_it', 'Maximum fit iterations', '最大拟合迭代次数', 'iterations / 次', 'int'),
    Field('fit_method', 'Gaussian width model', '高斯宽度模型', kind='fit'),
)
PICASSO_DEFAULTS = {'fit_eps': 0.001, 'fit_max_it': 100, 'fit_method': 'sigma'}
TS_CAMERA = (
    Field('offset', 'Camera offset', '相机偏置', 'ADU', 'real'),
    Field('photons2adu', 'Photoelectrons per A/D count', '每 ADU 对应光电子数', 'e⁻/ADU'),
    Field('isemgain', 'Enable EM gain', '启用 EM 增益', kind='bool', optional=True),
    Field('gainem', 'EM gain factor', 'EM 增益倍数', '×', optional=True),
    Field('readoutnoise', 'Readout noise', '读出噪声', 'e⁻', 'nonnegative', True),
    Field('quantumefficiency', 'Quantum efficiency', '量子效率', '0–1', 'fraction', True),
)
TS_ANALYSIS = (
    Field('filter', 'Filter', '滤波器', kind='ts_filter'),
    Field('scale', 'Wavelet scale', '小波尺度', 'px', optional=True),
    Field('order', 'Wavelet order', '小波阶数', kind='int', optional=True),
    Field('filterwidth', 'Filter sigma', '滤波 sigma', 'px', optional=True),
    Field('size', 'Filter kernel side', '滤波核边长', 'px', 'int', True),
    Field('size1', 'First averaging kernel side', '第一平均核边长', 'px', 'int', True),
    Field('size2', 'Second averaging kernel side', '第二平均核边长', 'px', 'int', True),
    Field('sigma1', 'First Gaussian sigma', '第一高斯 sigma', 'px', optional=True),
    Field('sigma2', 'Second Gaussian sigma', '第二高斯 sigma', 'px', optional=True),
    Field('pattern', 'Median kernel pattern', '中值滤波核形状', kind='ts_pattern', optional=True),
    Field('detector', 'Detector', '检测器', kind='ts_detector'),
    Field('connectivity', 'Detector neighborhood', '检测器邻域', kind='ts_connect', optional=True),
    Field('radius', 'Dilation radius', '膨胀半径', 'px', 'int', True),
    Field('watershed', 'Watershed segmentation', '分水岭分割', kind='bool', optional=True),
    Field('threshold', 'Detection threshold expression', '检测阈值表达式', 'macro / 宏', 'text', True),
    Field('estimator', 'PSF estimator', 'PSF 估计器', kind='ts_estimator'),
    Field('sigma', 'Initial PSF sigma', 'PSF 初始 sigma', 'px', optional=True),
    Field('fitradius', 'Fitting radius', '拟合半径', 'px', 'int', True),
    Field('method', 'Fitting method', '拟合方法', kind='ts_method', optional=True),
    Field('calibrationpath', '3D astigmatism calibration file', '3D 像散标定文件', kind='path', optional=True),
    Field('full_image_fitting', 'Fit full image', '拟合整幅图像', kind='bool', optional=True),
    Field('mfaenabled', 'Enable multi-emitter fitting', '启用多发射体拟合', kind='bool', optional=True),
    Field('nmax', 'Maximum emitters per fitting region', '每拟合区域最大发射体数', kind='int', optional=True),
    Field('pvalue', 'Model selection p-value', '模型选择 p 值', kind='fraction', optional=True),
    Field('keep_same_intensity', 'Same intensity for all emitters', '所有发射体使用相同强度', kind='bool', optional=True),
    Field('fixed_intensity', 'Limit emitter intensity range', '限制发射体强度范围', kind='bool', optional=True),
    Field('expected_intensity', 'Emitter intensity range (min:max)', '发射体强度范围（最小:最大）', 'counts / 计数', 'text', True),
    Field('renderer', 'Analysis renderer (batch)', '定位渲染器（批处理）', kind='ts_renderer'),
    Field('magnification', 'Visualization magnification', '可视化放大倍数', '×', optional=True),
    Field('repaint', 'Repaint interval', '刷新间隔', 'frames / 帧', 'int', True),
    Field('shifts', 'ASH shifts per axis', '每轴 ASH 平移次数', kind='int', optional=True),
    Field('threed', '3D visualization', '三维可视化', kind='bool', optional=True),
    Field('colorizez', 'Color by Z', '按 Z 着色', kind='bool', optional=True),
    Field('zrange', 'Z range (min:step:max)', 'Z 范围（最小:步长:最大）', 'nm', 'text', True),
    Field('zshifts', 'ASH Z shifts', 'ASH 的 Z 平移次数', kind='int', optional=True),
    Field('dxforce', 'Use fixed XY rendering width', '固定 XY 渲染宽度', kind='bool', optional=True),
    Field('dx', 'XY rendering width', 'XY 渲染宽度', 'nm', optional=True),
    Field('dzforce', 'Use fixed Z rendering width', '固定 Z 渲染宽度', kind='bool', optional=True),
    Field('dz', 'Z rendering width', 'Z 渲染宽度', 'nm', optional=True),
    Field('avg', 'Histogram averaging radius', '直方图平均半径', 'px', 'count', True),
)
TS_EXTRAS = (
    Field('extra_camera', 'Other camera macro options', '其他相机宏参数', 'macro / 宏', 'macro', True),
    Field('extra_analysis', 'Other analysis macro options', '其他分析宏参数', 'macro / 宏', 'macro', True),
)
MEANSHIFT = (
    Field('nTimeBin', 'Time bins', '时间箱数', 'bins / 箱', 'bins'),
    Field('rmax', 'Pair search radius', '配对搜索半径', 'nm'),
    Field('maxiter', 'Maximum iterations', '最大迭代次数', 'iterations / 次', 'int'),
    Field('calc_error', 'Estimate errors and weight pairs', '估计误差并对配对加权', kind='flag'),
    Field('broadsweep', 'Enable broad sweep', '启用宽搜索', kind='flag'),
    Field('delta_broad', 'Broad sweep width', '宽搜索窗口', 'nm'),
    Field('delta_narrow_ratio', 'Narrow sweep ratio', '窄搜索比例', '×'),
    Field('interp_method', 'Drift interpolation', '漂移插值方式', kind='interp'),
    Field('outlier_error', 'Outlier residual threshold', '离群残差阈值', 'nm', 'nonnegative'),
)
MEANSHIFT_DEFAULTS = dict(zip((f.key for f in MEANSHIFT), (20, 500, 200, 1, 0, 100, 3, 'linear', 50)))
NPCLOUD = (
    SEGMENT,
    Field('MaxSearchRadius_Pix1', 'Pass 1 XY search radius', '第一遍 XY 搜索半径', 'camera px / 相机 px'),
    Field('MaxSearchRadius_Pix2', 'Pass 2 XY search radius', '第二遍 XY 搜索半径', 'camera px / 相机 px'),
    Field('ReSampleFold', 'Resampling factor', '重采样系数', '×'),
    Field('TolZnm', 'Pass 1 Z tolerance (3D)', '第一遍 Z 容差（3D）', 'nm'),
    Field('TolZnm2', 'Pass 2 Z tolerance (3D)', '第二遍 Z 容差（3D）', 'nm'),
)
MORPHOLOGY = (
    RENDER,
    Field('sigma_px', 'Gaussian smoothing sigma', '高斯平滑 sigma', 'render px / 渲染 px', 'nonnegative'),
    Field('threshold', 'Smoothed density threshold', '平滑后密度阈值', 'counts/px / 计数每像素'),
    Field('connectivity', 'Connectivity', '连通性', 'neighbors / 邻域', 'connect'),
    Field('min_area_nm2', 'Minimum object area', '最小对象面积', 'nm²', 'nonnegative'),
    Field('exclude_border', 'Exclude border objects', '排除接触边缘的对象', kind='bool'),
    Field('metrics', 'MorphoLibJ measurements', 'MorphoLibJ 测量指标', kind='metrics'),
)
TS_POSTFIT = (
    Field('formula', 'Filter expression', '质量过滤表达式', kind='text', optional=True),
    Field('duplicates', 'Remove same-frame duplicates', '移除同帧重复点', kind='bool'),
    Field('duplicate_nm', 'Duplicate radius', '重复点半径', 'nm'),
    Field('density', 'Local density filter', '局部密度过滤', kind='bool'),
    Field('density_nm', 'Density radius', '密度搜索半径', 'nm'),
    Field('dimensions', 'Density dimensions', '密度计算维度', kind='dimensions'),
    Field('neighbors', 'Minimum neighbors', '最少邻居数', 'points / 点', 'int'),
    Field('merge', 'Merge across frames', '跨帧合并', kind='bool'),
    Field('merge_nm', 'Merge distance', '合并距离', 'nm'),
    Field('dark_frames', 'Maximum off frames', '最大熄灭帧数', 'frames / 帧', 'count'),
    Field('max_frames', 'Maximum frames per molecule (0 = unlimited)', '每分子最大帧数（0 为不限）', 'frames / 帧', 'count'),
    Field('z_weight', 'Merge Z weight', '合并 Z 权重', kind='nonnegative'),
)
PICASSO_POSTFIT = (
    Field('min_photons', 'Minimum photons', '最小光子数', 'photons / 光子', 'nonnegative', True),
    Field('max_precision_nm', 'Maximum XY uncertainty', '最大 XY 定位不确定度', 'nm', optional=True),
    Field('link', 'Picasso Link', 'Picasso Link 跨帧连接', kind='bool'),
    Field('link_nm', 'Link distance', '连接距离', 'nm'),
    Field('dark_frames', 'Maximum dark time', '最大暗帧数', 'frames / 帧', 'count'),
)
RECONSTRUCTION = (
    Field('pixel_size_nm', 'Reconstruction pixel size', '重建像素大小', 'nm/px'),
    Field('renderer', 'ThunderSTORM renderer', 'ThunderSTORM 渲染器', kind='renderer'),
    Field('averages', 'ASH shifts per axis', '每轴 ASH 平移次数', kind='int'),
)
STAGE_DEFAULTS = {
    'ThunderSTORM postfit': dict(zip((f.key for f in TS_POSTFIT), ('', False, 30, False, 100, '2D', 2, False, 20, 1, 0, .1))),
    'Picasso postfit': {'min_photons': None, 'max_precision_nm': None, 'link': False, 'link_nm': 20, 'dark_frames': 1},
    'reconstruction': {'pixel_size_nm': 10, 'renderer': 'Histograms', 'averages': 2},
}
STAGE_DEFAULTS['ThunderSTORM pre-drift'] = deepcopy(STAGE_DEFAULTS['ThunderSTORM postfit'])
STAGE_DEFAULTS['Picasso pre-drift'] = deepcopy(STAGE_DEFAULTS['Picasso postfit'])
STAGE_SECTIONS = {'reconstruction':'reconstruction', 'ThunderSTORM postfit':'postfit', 'Picasso postfit':'postfit',
                  'ThunderSTORM pre-drift':'pre_drift_postfit', 'Picasso pre-drift':'pre_drift_postfit'}
FIELDS = {'Picasso': (PIXEL, *PICASSO_CAMERA, *PICASSO_FIT),
          'ThunderSTORM': (PIXEL, *TS_CAMERA, *TS_ANALYSIS, *TS_EXTRAS),
          'meanshift': MEANSHIFT, 'npcloud': NPCLOUD, 'rrnpcloud': NPCLOUD,
          'aim': (SEGMENT,), 'morphology': MORPHOLOGY, 'ThunderSTORM postfit': TS_POSTFIT,
          'Picasso postfit': PICASSO_POSTFIT, 'reconstruction': RECONSTRUCTION}
FIELDS.update({'ThunderSTORM pre-drift':TS_POSTFIT,'Picasso pre-drift':PICASSO_POSTFIT})

FIXED = {
    'Picasso': ('Fixed: upstream 2D MLE and Qe = 1 (metadata only).', '固定：原版 2D MLE，Qe = 1（仅元数据）。'),
    'ThunderSTORM': ('Native method menus and method-specific parameters. Export: CSV. Blank optional camera options are omitted.',
                     '使用原版方法菜单及其对应参数，定位结果导出为 CSV。空白可选相机参数不传给宏。'),
    'meanshift': ('Fixed: author time bin construction and drift origin. Flags use 0 = off, 1 = on.',
                  '固定：作者的时间分箱方式和漂移参考原点。标志位 0 为关闭，1 为开启。'),
    'npcloud': ('Fixed: report the author’s first pass. The author routine also computes pass 2.',
                '固定：输出作者算法第一遍结果。作者例程还会计算第二遍。'),
    'rrnpcloud': ('Fixed: report the author’s combined result after pass 2.', '固定：输出作者算法第二遍完成后的合并结果。'),
    'aim': ('Fixed: intersection distance 20 nm and local search radius 60 nm. The last localized frame must divide into at least two complete segments.',
            '固定：相交距离 20 nm，局部搜索半径 60 nm。最后一个定位帧的帧号须能分成至少两个完整段。'),
    'morphology': ('Fixed: XY density projection, Gaussian smoothing, then connected components in MorphoLibJ.',
                   '固定：在 XY 平面渲染密度，经高斯平滑后使用 MorphoLibJ 识别连通对象。'),
    'ThunderSTORM postfit': ('Native ThunderSTORM. Order: quality filter, duplicates, density, merge. Blank formula skips quality filtering.',
                            '调用原版 ThunderSTORM，依次进行质量过滤、去重、密度过滤和合并。表达式留空时跳过质量过滤。'),
    'Picasso postfit': ('Filters use the fitted photons and XY precision. Link uses native Picasso. Blank bounds skip the corresponding filter.',
                        '按拟合光子数和 XY 精度过滤。跨帧连接调用原版 Picasso Link。过滤阈值可留空。'),
    'reconstruction': ('Native ThunderSTORM 2D rendering. ASH shifts apply to Averaged shifted histograms.',
                       '调用原版 ThunderSTORM 进行二维重建。平移次数仅用于平均平移直方图。'),
}
FIXED.update({
    'ThunderSTORM pre-drift':('Native ThunderSTORM cleanup before drift. Configure quality, duplicates, density and merge independently of the post-drift group.',
                             '漂移前调用原版 ThunderSTORM 清理定位。质量过滤、去重、密度过滤和合并参数与漂移后组独立。'),
    'Picasso pre-drift':('Photon and precision filters and native Picasso Link before drift. Settings are independent of the post-drift group.',
                         '漂移前使用光子数、定位精度过滤及原版 Picasso Link。参数与漂移后组独立。')})

THUNDERSTORM_FILTER_HELP = (
    'Filter expression is a per-localization table expression, not a number alone. '
    'Example: intensity>0. Combine comparisons with & or |. Use column names without unit suffixes; '
    'bounds use the imported table units. This is a syntax example, not a recommended scientific cutoff. '
    'Leave blank to skip the formula filter.',
    '质量过滤表达式须针对每个定位点计算，不能只填一个数字。语法示例：intensity>0；'
    '多个比较条件用 & 或 | 连接。列名不带单位后缀，阈值使用导入表的单位。'
    '此示例仅说明写法，不代表推荐的科学阈值。留空表示跳过表达式过滤。',
)
for panel in ('ThunderSTORM pre-drift', 'ThunderSTORM postfit'):
    FIXED[panel] = tuple(f'{note}\n{help_text}' for note, help_text in zip(FIXED[panel], THUNDERSTORM_FILTER_HELP))

CLEANUP_EMPTY_HELP = (
    'If no operations are enabled, this group passes the input through unchanged.',
    '所有操作均未启用时，本组将原样传递输入数据。',
)
for panel in ('ThunderSTORM pre-drift','ThunderSTORM postfit','Picasso pre-drift','Picasso postfit'):
    FIXED[panel] = tuple(f'{note}\n{help_text}' for note, help_text in zip(FIXED[panel], CLEANUP_EMPTY_HELP))

MACRO_TOKEN = re.compile(r'([\w.-]+)(?:=(?:\[([^\[\]\r\n]*)\]|([^\s\[\]]+)))?(?=\s|$)')


def macro_options(text):
    if not isinstance(text, str) or '\n' in text or '\r' in text:
        raise ValueError('ImageJ macro options must occupy one line.')
    tokens = {}
    rest = text.strip()
    while rest:
        match = MACRO_TOKEN.match(rest)
        if match is None:
            raise ValueError(f'Invalid ImageJ macro option near {rest[:40]!r}.')
        key, bracketed, plain = match.groups()
        key = key.lower()
        if key in tokens:
            raise ValueError(f'Duplicate ImageJ macro option: {key}.')
        tokens[key] = bracketed if bracketed is not None else plain
        rest = rest[match.end():].lstrip()
    return tokens


def macro_text(options):
    parts = []
    for key, value in options.items():
        if value is None:
            parts.append(key)
        else:
            value = display(value)
            if any(char in value for char in '[]\r\n'):
                raise ValueError(f'{key} contains an invalid ImageJ macro character.')
            parts.append(f'{key}=[{value}]' if any(char.isspace() for char in value) or not value else f'{key}={value}')
    return ' '.join(parts)


def display(value):
    if isinstance(value, bool):
        return str(value).lower()
    return '' if value is None else str(value)


def parse_field(field, value):
    if field.kind == 'metrics':
        return parse_metrics(value)
    if field.kind == 'real':
        try:
            result = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f'{field.en}: enter a finite number.') from error
        if not math.isfinite(result):
            raise ValueError(f'{field.en}: enter a finite number.')
        return result
    text = display(value).strip()
    if not text and field.optional:
        return None
    if field.choices:
        if text not in field.choices:
            raise ValueError(f'{field.en}: choose {", ".join(field.choices)}.')
        if field.kind == 'bool':
            return text == 'true'
        return int(text) if field.kind in ('flag', 'connect') else text
    if field.kind in ('text', 'macro', 'path'):
        if not text or '\n' in text or '\r' in text:
            raise ValueError(f'{field.en}: enter a single line.')
        if field.kind=='path' and not Path(text).expanduser().is_file():
            raise ValueError(f'{field.en}: select an existing calibration file.')
        return text
    value = runner.number(text, field.en, integer=field.kind in ('int', 'bins', 'odd', 'count'),
                          minimum={'bins': 2, 'odd': 3}.get(field.kind, 0),
                          inclusive=field.kind in ('nonnegative', 'bins', 'odd', 'fraction', 'count'))
    if field.kind == 'odd' and value % 2 == 0:
        raise ValueError('The Picasso fitting box side must be odd.')
    if field.kind == 'fraction' and value > 1:
        raise ValueError(f'{field.en} must be between 0 and 1.')
    return value


def fields_from_macros(localization):
    result = {}
    for key, fields, extra in zip(('camera_options', 'analysis_options'), (TS_CAMERA, TS_ANALYSIS), TS_EXTRAS):
        options = macro_options(localization[key])
        if key == 'camera_options':
            options.pop('pixelsize', None)
        for field in fields:
            if field.key in options:
                option = options.pop(field.key)
                result[field.key] = 'true' if option is None and field.kind == 'bool' else option
        result[extra.key] = macro_text(options)
    if result.get('filter') in ('Gaussian filter','Lowered Gaussian filter') and 'filterwidth' not in result:
        # Legacy recorder macros shared sigma between filter and estimator.
        result['filterwidth'] = result.get('sigma',1.6)
    return result


def values(config, panel):
    if panel in STAGE_DEFAULTS:
        key = STAGE_SECTIONS[panel]
        return {**STAGE_DEFAULTS[panel], **config.get(key, {})}
    if panel == 'Picasso':
        loc = config['localization']
        return {'camera_pixel': config['input']['pixel_size_nm'], **loc['camera'],
                'box_size': loc['box_size'], 'min_net_gradient': loc['min_net_gradient'],
                **{key: loc.get(key, default) for key, default in PICASSO_DEFAULTS.items()}}
    if panel == 'ThunderSTORM':
        return {'camera_pixel': config['input']['pixel_size_nm'], **ts.defaults(fields_from_macros(config['localization']))}
    if panel == 'morphology':
        return {'render_pixel': config['render']['pixel_size_nm'], 'exclude_border': False,
                'metrics': METRIC_DEFAULTS.copy(), **config['morphology']}
    drift = config['drift']
    options = drift.get('parameters', {})
    if panel == 'meanshift':
        return {**MEANSHIFT_DEFAULTS, **options.get('meanshift', {})}
    if panel in ('npcloud', 'rrnpcloud'):
        return {'segment_frames': drift['segment_frames'], 'TolZnm': 110, 'TolZnm2': 90, **options.get('npcloud', {})}
    return {'segment_frames': drift['segment_frames']}


def set_values(config, panel, incoming):
    if panel=='ThunderSTORM':
        incoming = dict(incoming)
        extras = macro_options(incoming.get('extra_analysis') or '')
        # Older presets stored newly exposed controls in the free-form field.
        for field in TS_ANALYSIS:
            if field.key in extras:
                if incoming.get(field.key) not in (None, '', ts.defaults({}).get(field.key)):
                    raise ValueError('Set named ThunderSTORM options in their dedicated fields.')
                incoming[field.key] = extras.pop(field.key)
        incoming['extra_analysis'] = macro_text(extras)
        active = ts.active_keys(incoming)
        analysis_keys = {f.key for f in TS_ANALYSIS}
        completed = ts.defaults(incoming)
        parsed = {f.key: parse_field(f,completed.get(f.key)) if f.key not in analysis_keys or f.key in active else None
                  for f in FIELDS[panel]}
        if 'calibrationpath' in active and not parsed['calibrationpath']:
            raise ValueError('Select a calibration file for the 3D astigmatism estimator.')
    else:
        parsed = {field.key: parse_field(field, incoming.get(field.key)) for field in FIELDS[panel]}
    if panel in STAGE_DEFAULTS:
        if panel.startswith('ThunderSTORM ') and any(c in (parsed['formula'] or '') for c in '[]'):
            raise ValueError('A ThunderSTORM filter expression cannot contain square brackets.')
        key = STAGE_SECTIONS[panel]
        config[key] = parsed
    elif panel in runner.BACKENDS:
        config['input']['pixel_size_nm'] = parsed.pop('camera_pixel')
        loc = config['localization']
        if panel == 'Picasso':
            loc['camera'] = {field.key: parsed.pop(field.key) for field in PICASSO_CAMERA}
            loc.update(parsed)
        else:
            for key, fields, extra in zip(('camera_options', 'analysis_options'), (TS_CAMERA, TS_ANALYSIS), TS_EXTRAS):
                options = {f.key: parsed[f.key] for f in fields if parsed[f.key] is not None}
                extensions = macro_options(parsed[extra.key] or '')
                reserved = {field.key for field in fields} | ({'pixelsize'} if key == 'camera_options' else set())
                if reserved.intersection(extensions):
                    raise ValueError('Set named ThunderSTORM options in their dedicated fields.')
                loc[key] = macro_text({**options, **extensions})
    elif panel == 'morphology':
        config['render']['pixel_size_nm'] = parsed.pop('render_pixel')
        config['morphology'].update(parsed)
    else:
        drift = config['drift']
        if 'segment_frames' in parsed:
            drift['segment_frames'] = parsed.pop('segment_frames')
        if panel != 'aim':
            drift['parameters']['meanshift' if panel == 'meanshift' else 'npcloud'] = parsed


def section_key(panel, backend):
    return (panel, backend) if panel in runner.METHODS.values() else (panel,)


def export_preset(profile, modules, pixel, period, render):
    all_stages = runner.DEFAULT_MODULES if profile.mode == 'raw' else runner.DEFAULT_MODULES[1:]
    config = runner.configured_profile(profile, all_stages, pixel, period, None, render)
    return portable_preset(config, modules)


def portable_preset(config, modules):
    config = deepcopy(config)
    config['modules'] = list(modules)
    config['input']['path'] = ''
    config['output_dir'] = 'results/morstorm-preset'
    config['drift'].pop('official', None)
    config['morphology']['enabled'] = 'morphology' in modules
    config['morphology']['metrics'] = parse_metrics(config['morphology'].get('metrics'))
    config['morphology'].pop('fiji_dir', None)
    config.pop('local_b_provider_dir', None)
    config.pop('table_python', None)
    config.pop('execution_engine', None)
    config.pop('crop_applied', None)
    config.pop('java_memory_resolved', None)
    if 'localization' in config:
        for key in ('fiji_dir', 'python_executable', 'java_executable'):
            config['localization'].pop(key, None)
    return config


def import_preset(path, backend_hint):
    """Load a schema-1 profile or a saved run without adopting local paths or an engine."""
    config = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(config, dict) or config.get('schema_version', 1) != 1:
        raise ValueError('Select a MorSTORM schema-1 JSON preset.')
    try:
        inp = config['input']
        mode = {'movie': 'raw', 'localizations': 'cached'}[inp['kind']]
        method = config['drift']['method'].lower()
        backend = config.get('parameter_preset') or config.get('localization', {}).get('backend')
        if backend is None:
            backend = {'thunderstorm': 'ThunderSTORM', 'picasso': 'Picasso'}.get(inp.get('format'), backend_hint)
        backend = next((item for item in runner.BACKENDS if item.lower() == backend.lower()), None)
        profile = runner.load_profile(mode, backend, method)
        stages = runner.MODULES if mode == 'raw' else runner.MODULES[1:]
        legacy_stages = [stage for stage in stages if stage in runner.DEFAULT_MODULES
                         and (stage != 'morphology' or config.get('morphology', {}).get('enabled', True))]
        selected = config.get('modules', legacy_stages)
        if not isinstance(selected, list) or not selected or any(stage not in stages for stage in selected):
            raise ValueError('The preset stages do not match its input type.')
        if mode == 'raw' and 'localize' not in selected:
            raise ValueError('The preset stages do not match its input type.')
        incoming = deepcopy(profile.config)
        incoming['input'].update(inp)
        for key in ('localization','render','morphology','pre_drift_postfit','postfit','reconstruction'):
            if key in config:
                incoming.setdefault(key, {}).update(config[key])
        source_drift = config['drift']
        incoming['drift'].update(source_drift)
        opts = source_drift.get('parameters', {})
        if method == 'meanshift':
            extras = {**source_drift.get('official_options', {}), **opts.get('meanshift', {})}
            if 'nTimeBin' in source_drift:
                extras['nTimeBin'] = source_drift['nTimeBin']
            if set(extras) - set(MEANSHIFT_DEFAULTS):
                raise ValueError('The preset contains an unsupported MeanShift option.')
            incoming['drift']['parameters'] = {'meanshift': {**profile.config['drift']['parameters']['meanshift'], **extras}}
        elif method in ('npcloud', 'rrnpcloud'):
            extras = opts.get('npcloud', {})
            if set(extras) - {field.key for field in NPCLOUD[1:]}:
                raise ValueError('The preset contains an unsupported NP-Cloud option.')
            defaults = profile.config['drift']['parameters']['npcloud'].copy()
            if 'radius_nm' in source_drift:
                px = runner.number(inp.get('pixel_size_nm'), 'Camera pixel size')
                radius = runner.number(source_drift['radius_nm'], 'Search radius') / px
                defaults.update(MaxSearchRadius_Pix1=radius, MaxSearchRadius_Pix2=0.75*radius)
            incoming['drift']['parameters'] = {'npcloud': {**defaults, **extras}}
        elif opts.get('aim') or source_drift.get('intersect_nm', 20) != 20 or source_drift.get('radius_nm', 60) != 60:
            raise ValueError('AIM intersection distance and search radius are fixed by the author.')

        panels = (backend, method, 'morphology') if mode == 'raw' else (method, 'morphology')
        resolved = deepcopy(profile.config)
        resolved['file_timeout_minutes'] = runner.file_timeout_minutes(config)
        resolved['continue_on_error'] = runner.continue_on_error(config)
        resolved['folder_skip_completed'] = runner.folder_skip_completed(config)
        import java_memory
        resolved['java_memory_percent'] = java_memory.validate_percent(config.get('java_memory_percent',50))
        resolved['input']['pixel_size_nm'] = runner.number(incoming['input']['pixel_size_nm'], 'Camera pixel size')
        if mode == 'raw':
            skipped = raw_crop.validate_skip(config.get('raw_skip_frames', 0))
            if skipped:
                resolved['raw_skip_frames'] = skipped
            crop = raw_crop.validate(config.get('raw_crop'))
            if crop:
                resolved['raw_crop'] = crop
        for panel in panels:
            set_values(resolved, panel, values(incoming, panel))
        if mode=='raw' and backend=='ThunderSTORM' and 'camera_reference' in config:
            from camera_reference import matches_settings
            if matches_settings(values(resolved,backend),config['camera_reference']):
                resolved['camera_reference']=deepcopy(config['camera_reference'])
        for key, panel in (('pre_drift_postfit',f'{backend} pre-drift'),('postfit',f'{backend} postfit'),('reconstruction','reconstruction')):
            if key in config:
                set_values(resolved, panel, values(incoming, panel))
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError('The file is missing a required MorSTORM preset field or has an invalid value.') from error
    return replace(profile, config=resolved), tuple(stage for stage in stages if stage in selected)
