"""Save the submitted settings and document image-to-localization relationships."""
from copy import deepcopy
from datetime import datetime, timezone
import json

import parameters
import runner


def save_parameters(folder, config):
    snapshot = deepcopy(config)
    modules = snapshot['modules']
    panels = []
    if 'localize' in modules:
        panels.append(snapshot['parameter_preset'])
    if 'drift' in modules:
        panels.append(snapshot['drift']['method'])
    if 'postfit' in modules:
        panels.append(f'{snapshot["parameter_preset"]} postfit')
    if 'reconstruct' in modules:
        panels.append('reconstruction')
    if 'morphology' in modules:
        panels.append('morphology')
    details = {}
    for panel in panels:
        values = parameters.values(snapshot, panel)
        details[panel] = {field.key: values.get(field.key) for field in parameters.FIELDS[panel]}
    snapshot['parameter_details'] = details
    snapshot['snapshot_written_utc'] = datetime.now(timezone.utc).isoformat()
    runner.save_json(folder/'parameters.json', snapshot)
    runner.save_json(folder/'parameters-preset.json', parameters.portable_preset(config, modules))

    def cell(value):
        text = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else parameters.display(value)
        return text.replace('|', '\\|').replace('\r', '').replace('\n', '<br>') or '—'

    lines = ['# Run parameters / 运行参数', '',
             '| Setting / 项目 | Value / 数值 |', '| --- | --- |']
    for key, value in (('Engine / 运行引擎', config['execution_engine']),
                       ('Stages / 模块顺序', modules),
                       ('Input / 输入', config['input']),
                       ('Output / 输出', config['output_dir']),
                       ('Fiji', config['morphology'].get('fiji_dir')),
                       ('Crop percent / 裁剪比例', config.get('raw_crop')),
                       ('Applied crop / 实际裁剪范围', config.get('crop_applied'))):
        lines.append(f'| {key} | {cell(value)} |')
    for panel in panels:
        lines.extend(['', f'## {panel}', '', parameters.FIXED[panel][0], '', parameters.FIXED[panel][1], '',
                      '| Parameter | 参数 | Unit / 单位 | Value / 数值 |', '| --- | --- | --- | --- |'])
        for field in parameters.FIELDS[panel]:
            lines.append(f'| {field.en} | {field.zh} | {field.unit} | {cell(details[panel][field.key])} |')
    if 'morphology' in modules:
        lines.extend(['', 'ObjectLabel identifies the same object in labels.tif and morphology.csv.',
                      'LocalizationCount counts the rows entering quantification. Each merged or linked row counts once.',
                      'ObjectLabel 对应标签图和定量表中的同一对象。LocalizationCount 按进入定量的定位表行计数，合并或连接后的记录各计一次。',
                      '', 'Use parameters-preset.json to load these settings in either desktop variant.',
                      '可用 parameters-preset.json 在 A/B 工作台中重新载入参数。'])
    (folder/'parameters.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')


def save_object_map(folder, result):
    if 'morphology' not in result:
        return
    import pandas as pd

    objects = pd.read_csv(folder/'morphology.csv')
    assignments = pd.read_csv(folder/'assignments.csv')
    expected = assignments.loc[assignments.label > 0].groupby('label').size()
    actual = objects.set_index('ObjectLabel').LocalizationCount.astype('int64')
    if not actual.equals(expected.reindex(actual.index, fill_value=0).astype('int64').rename('LocalizationCount')):
        raise ValueError('Object localization counts disagree with assignments.')
    links = pd.read_csv(folder/'localization-objects.csv', usecols=['row_id', 'ObjectLabel'])
    if not links.rename(columns={'ObjectLabel':'label'}).equals(assignments):
        raise ValueError('The detailed object map disagrees with assignments.')
    unassigned = int((assignments.label == 0).sum())
    if int(actual.sum())+unassigned != len(assignments):
        raise ValueError('Assigned and unassigned localization counts do not cover the quantification table.')
    metadata = {
        'schema_version': 1, 'object_table': 'morphology.csv',
        'localization_table': 'localization-objects.csv',
        'quantification_input': 'quantification-localizations.csv',
        'row_id': '1-based row in the quantification input table',
        'object_label': 'ObjectLabel equals the integer pixel value in labels.tif; 0 denotes background',
        'count_unit': 'rows entering morphology; merged or linked rows count once',
        'objects': len(objects), 'assigned_localizations': int(actual.sum()),
        'unassigned_localizations': unassigned,
        'label_grid': {'image': 'labels.tif', **result['render']},
        'reconstructed_images': [
            {'image': 'density.tif', **result['render']},
            {'image': 'density_smoothed.tif', **result['render']}],
        'metric_definitions': 'measurement-columns.json',
        'coordinate_rule': 'col=floor((x_nm-origin_x_nm)/pixel_size_nm); row=floor((y_nm-origin_y_nm)/pixel_size_nm)',
    }
    if 'reconstruct' in result:
        metadata['reconstructed_images'].append({'image': result['reconstruct']['output'], **result['reconstruct']})
    runner.save_json(folder/'object-map.json', metadata)
