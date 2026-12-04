"""Human-readable MeanShift progress; pair counts are not completion estimates."""


def describe(payload, language='en'):
    zh = language == 'zh'
    phase = payload.get('phase')
    if phase == 'prepare':
        n, bins = payload['localizations'], payload['bins']
        return f'MeanShift · {n:,} 个定位点 · {bins} 个时间箱' if zh else f'MeanShift · {n:,} localizations · {bins} time bins'
    reference = payload.get('reference', False)
    group = ('参考时间箱' if zh else 'Reference bin') if reference else (
        f'时间箱 {payload.get("bin_a", "?")}↔{payload.get("bin_b", "?")} · {payload.get("index", 0)}/{payload.get("total", 0)}'
        if zh else f'Bins {payload.get("bin_a", "?")}↔{payload.get("bin_b", "?")} · {payload.get("index", 0)}/{payload.get("total", 0)}')
    if phase == 'extract':
        return f'{group} · 正在提取候选点对' if zh else f'{group} · extracting candidate pairs'
    if phase == 'precision':
        return f'参考时间箱 · {payload["pairs"]:,} 对 · 正在拟合精度' if zh else f'Reference bin · {payload["pairs"]:,} pairs · fitting precision'
    if phase == 'solve':
        return 'MeanShift · 正在求解漂移曲线' if zh else 'MeanShift · solving drift curve'
    pairs = payload.get('pairs', 0)
    memory = payload.get('bytes', 0) / 1024**3
    if phase == 'iterate':
        iteration, limit = payload.get('iteration', 0), payload.get('maxiter', 0)
        return (f'{group} · {pairs:,} 对 · 点对数组 {memory:.2f} GiB · 迭代 {iteration}/{limit}' if zh else
                f'{group} · {pairs:,} pairs · pair array {memory:.2f} GiB · iteration {iteration}/{limit}')
    if phase == 'broad':
        return f'{group} · 正在粗搜索' if zh else f'{group} · broad search'
    if phase == 'pair_done':
        return f'{group} · 已完成比较' if zh else f'{group} · comparison complete'
    return 'MeanShift · 正在校正漂移' if zh else 'MeanShift · correcting drift'
