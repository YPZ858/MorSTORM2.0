"""Native ThunderSTORM 1.3 menu names and method-specific macro parameters.

Names and defaults are taken from the upstream module parameter trackers.
filterwidth is scoped by the MorSTORM bridge so filter sigma and PSF sigma
remain independent despite the upstream macro's duplicate sigma key.
"""
FILTERS = {
    'Wavelet filter (B-Spline)': {'scale': 2., 'order': 3},
    'Averaging (Box) filter': {'size': 3},
    'Difference of averaging filters': {'size1': 3, 'size2': 5},
    'Gaussian filter': {'filterwidth': 1.6},
    'Lowered Gaussian filter': {'filterwidth': 1.6},
    'Difference-of-Gaussians filter': {'sigma1': 1., 'sigma2': 1.6},
    'Median filter': {'size': 3, 'pattern': 'box'},
    'No filter': {},
}
VARIABLES = dict(zip(FILTERS, ('Wave.F1', 'Box.F', 'DoB.F', 'Gauss.F', 'LowGauss.F', 'DoG.F', 'Med.F', 'I')))
DETECTORS = {
    'Local maximum': {'connectivity': '8-neighbourhood'},
    'Centroid of connected components': {'watershed': False},
    'Non-maximum suppression': {'radius': 1},
}
GAUSSIAN = {'sigma': 1.6, 'fitradius': 3, 'method': 'Weighted Least squares',
            'full_image_fitting': False, 'mfaenabled': False}
ESTIMATORS = {
    'PSF: Integrated Gaussian': GAUSSIAN,
    'PSF: Gaussian': GAUSSIAN,
    'PSF: Elliptical Gaussian (3D astigmatism)': {**GAUSSIAN, 'calibrationpath': ''},
    'Radial symmetry': {'fitradius': 5},
    'Centroid of local neighborhood': {'fitradius': 3},
    'No estimator': {},
}
MFA = {'nmax': 5, 'pvalue': 1e-6, 'keep_same_intensity': True,
       'fixed_intensity': False, 'expected_intensity': '500:2500'}
RENDER_COMMON = {'magnification': 5., 'repaint': 50, 'threed': False, 'colorizez': False, 'zrange': '-500:100:500'}
RENDERERS = {
    'No Renderer': {},
    'Histograms': {**RENDER_COMMON, 'dxforce': False, 'dx': 20., 'dzforce': False, 'dz': 100., 'avg': 0},
    'Averaged shifted histograms': {**RENDER_COMMON, 'shifts': 2, 'zshifts': 2},
    'Normalized Gaussian': {**RENDER_COMMON, 'dxforce': False, 'dx': 20., 'dzforce': False, 'dz': 100.},
    'Scatter plot': RENDER_COMMON,
}
SELECTIONS = {'filter': FILTERS, 'detector': DETECTORS, 'estimator': ESTIMATORS, 'renderer': RENDERERS}
SELECTION_DEFAULTS = dict(zip(SELECTIONS, ('Wavelet filter (B-Spline)', 'Local maximum', 'PSF: Integrated Gaussian', 'No Renderer')))


def defaults(values):
    result = {**SELECTION_DEFAULTS, **{key:value for key,value in values.items() if value is not None and value != ''}}
    defaults = {'threshold': 'std('+VARIABLES.get(result['filter'], 'Wave.F1')+')'}
    for key, options in SELECTIONS.items():
        defaults.update(options.get(result[key], {}))
    if result['estimator'] in tuple(ESTIMATORS)[:3]:
        defaults.update(MFA)
    return {**defaults, **result}


def active_keys(values):
    result = defaults(values)
    active = {*SELECTIONS, 'threshold'}
    for key, options in SELECTIONS.items():
        active.update(options.get(result[key], {}))
    if result['estimator'] in tuple(ESTIMATORS)[:3] and str(result.get('mfaenabled', False)).lower()=='true':
        active.update(MFA)
        if str(result.get('fixed_intensity', False)).lower()!='true':
            active.discard('expected_intensity')
    if result['renderer']!='No Renderer':
        if str(result.get('threed', False)).lower()!='true':
            active.difference_update(('zrange','zshifts','dz','dzforce'))
        if str(result.get('dxforce', False)).lower()!='true':
            active.discard('dx')
        if str(result.get('dzforce', False)).lower()!='true':
            active.discard('dz')
    return active
