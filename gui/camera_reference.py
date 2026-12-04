"""Estimate ThunderSTORM offset and photons2adu on a noise-equivalent scale.

The spectral mean/variance principle follows Heintzmann et al.,
arXiv:1611.05654. This implementation uses adjacent-frame differences to
cancel fixed spatial offsets and estimates uncertainty by resampling pairs.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import tifffile

import raw_crop


REFERENCE = 'https://arxiv.org/abs/1611.05654'


class Cancelled(Exception):
    pass


def check_cancel(cancelled):
    if cancelled():
        raise Cancelled('Camera reference analysis cancelled.')


@contextmanager
def movie_frames(path):
    with tifffile.TiffFile(path) as tiff:
        series = raw_crop.movie_series(tiff)
        if len(series.shape) != 3:
            raise ValueError('Camera reference analysis needs a stack with at least four frames.')
        count, height, width = series.shape
        if count < 4:
            raise ValueError('Camera reference analysis needs a stack with at least four frames.')
        if len(series.pages) == count and series.pages[0].shape == (height, width):
            reader = lambda index: series.pages[int(index)].asarray()
        else:
            mapped = tifffile.memmap(path, series=0)
            reader = lambda index: np.asarray(mapped[int(index)])
        metadata = {'shape_tyx': [count, height, width], 'dtype': str(series.dtype),
                    'description': str(tiff.pages[0].description or '')[:4000]}
        yield reader, metadata


def fit_line(x, y):
    center = float(np.median(x))
    span = float(np.ptp(x))
    if span <= np.finfo(float).eps*max(1, abs(center)):
        raise ValueError('The sampled regions have too little brightness variation for a camera reference.')
    design = np.column_stack(((x-center)/span, np.ones(len(x))))
    weights = np.ones(len(x))
    for _ in range(12):
        parameters = np.linalg.lstsq(design*np.sqrt(weights[:,None]), y*np.sqrt(weights), rcond=None)[0]
        predicted = design@parameters
        noise_scale = np.maximum(np.abs(predicted), max(float(np.median(y))*.05, 1e-12))
        residual = (y-predicted)/noise_scale
        scale = max(float(np.median(np.abs(residual-np.median(residual))))/.67448975, 1e-8)
        huber = np.minimum(1, 1.345*scale/np.maximum(np.abs(residual), 1e-12))
        weights = huber/noise_scale**2
        weights /= weights.max()
    slope = float(parameters[0]/span)
    intercept = float(parameters[1]-slope*center)
    return slope, intercept


def infer_ceiling(histogram, dtype):
    occupied = np.flatnonzero(histogram)
    if not len(occupied):
        return None
    maximum = int(occupied[-1])
    if maximum == np.iinfo(dtype).max:
        return maximum
    power_boundary = maximum > 1 and ((maximum+1)&maximum) == 0
    neighbors = histogram[max(0,maximum-16):maximum]
    if (power_boundary and histogram[maximum] >= histogram.sum()*1e-4
            and histogram[maximum] >= 20*max(1,float(np.mean(neighbors)))):
        return maximum
    return None


def analyze(path, *, pairs=48, tile_size=128, cutoff=.45, region=None, skip_frames=0,
            cancelled=lambda:False, notify=lambda message:None):
    path = Path(path).expanduser().resolve()
    original_stat = path.stat()
    if not isinstance(pairs, int) or isinstance(pairs, bool) or not 2 <= pairs <= 256:
        raise ValueError('Sampled pairs must be an integer between 2 and 256.')
    if not isinstance(tile_size, int) or isinstance(tile_size, bool) or not 16 <= tile_size <= 512:
        raise ValueError('Tile size must be an integer between 16 and 512 pixels.')
    if not np.isfinite(cutoff) or not .25 <= cutoff <= .49:
        raise ValueError('The spectral cutoff must be between 0.25 and 0.49 cycles/pixel.')
    region = raw_crop.validate(region)
    skip_frames = raw_crop.validate_skip(skip_frames)
    rows = []
    lag2_rows = []
    digest = sha256()
    with movie_frames(path) as (read, metadata):
        count, height, width = metadata['shape_tyx']
        if count-skip_frames < 4:
            raise ValueError('Camera reference analysis needs at least four frames after skipping.')
        bounds = [0,0,width,height]
        if region:
            bounds = [int(np.floor(region['left']*width/100)), int(np.floor(region['top']*height/100)),
                      int(np.ceil(region['right']*width/100)), int(np.ceil(region['bottom']*height/100))]
        left, top, right, bottom = bounds
        size = min(tile_size, 2**int(np.floor(np.log2(min(right-left,bottom-top)))))
        if size < 16:
            raise ValueError('The camera reference region must be at least 16 by 16 pixels.')
        starts = np.unique(np.linspace(skip_frames,count-2,min(pairs,(count-skip_frames)//2),dtype=int))
        dtype = np.dtype(metadata['dtype'])
        if dtype.kind != 'u' or dtype.itemsize > 2:
            raise ValueError('Camera reference analysis accepts unscaled unsigned 8-bit or 16-bit raw stacks.')
        histogram = np.zeros(np.iinfo(dtype).max+1, dtype=np.int64)
        for index in starts:
            check_cancel(cancelled)
            image = np.ascontiguousarray(read(index)[top:bottom,left:right])
            histogram += np.bincount(image.ravel().astype(np.int64),minlength=len(histogram))
            digest.update(image.tobytes())
        ceiling = infer_ceiling(histogram, dtype)
        saturation = float(histogram[ceiling]/histogram.sum()) if ceiling is not None else 0.
        window = np.outer(np.hanning(size),np.hanning(size))
        squared = window**2
        normalization = squared.sum()
        fx,fy = np.meshgrid(np.fft.fftfreq(size),np.fft.fftfreq(size))
        cutoffs = sorted(set((max(.25,cutoff-.10), max(.25,cutoff-.05),cutoff)))
        masks = [(np.hypot(fx,fy)>value)&(np.abs(fx)>2/size)&(np.abs(fy)>2/size) for value in cutoffs]
        rejected = 0
        for group,index in enumerate(starts):
            check_cancel(cancelled)
            first = np.asarray(read(index)[top:bottom,left:right],dtype=float)
            second = np.asarray(read(index+1)[top:bottom,left:right],dtype=float)
            third = np.asarray(read(index+2)[top:bottom,left:right],dtype=float) if group%4==0 and index+2<count else None
            digest.update(np.ascontiguousarray(second.astype(dtype)).tobytes())
            for y in range(0,first.shape[0]-size+1,size):
                for x in range(0,first.shape[1]-size+1,size):
                    a,b = (image[y:y+size,x:x+size] for image in (first,second))
                    if ceiling is not None and np.mean((a>=ceiling)|(b>=ceiling)) > .001:
                        rejected += 1
                        continue
                    if np.mean((a==0)|(b==0)) > .001:
                        rejected += 1
                        continue
                    difference = (a-b)/np.sqrt(2)
                    power = np.abs(np.fft.fft2((difference-difference.mean())*window))**2/normalization
                    mean = float(np.sum((a+b)*.5*squared)/normalization)
                    variances = [float(np.mean(power[mask])) for mask in masks]
                    if min(variances) <= 0:
                        rejected += 1
                        continue
                    rows.append([group,int(index)+1,x+left,y+top,mean,*variances])
                    if third is not None:
                        c = third[y:y+size,x:x+size]
                        clipped = (ceiling is not None and np.mean(c>=ceiling)>.001) or np.mean(c==0)>.001
                        if not clipped:
                            delta = (a-c)/np.sqrt(2)
                            spectrum = np.abs(np.fft.fft2((delta-delta.mean())*window))**2/normalization
                            lag2_rows.append([float(np.sum((a+c)*.5*squared)/normalization),float(np.mean(spectrum[masks[-1]]))])
            notify(f'Pair {group+1}/{len(starts)} · {len(rows)} usable tiles')
    if len(rows) < 12:
        raise ValueError('Too few unsaturated, nonconstant tiles support the noise/brightness fit.')
    data = np.asarray(rows,dtype=float)
    used_groups = set(data[:,0].astype(int))
    x,y = data[:,4],data[:,-1]
    train = (data[:,0].astype(int)%4 != 3) if len(starts)>=8 else np.ones(len(data),dtype=bool)
    slope,intercept = fit_line(x[train],y[train])
    if not np.isfinite(slope) or slope <= 0:
        raise ValueError('The noise/brightness fit has no positive slope. Inspect clipping, rescaling, or noise correlations.')
    predicted = slope*x+intercept
    denominator = np.sum((y-y.mean())**2)
    r_squared = float(1-np.sum((y-predicted)**2)/denominator) if denominator else None
    relative_error = float(np.median(np.abs(y-predicted)/y))
    holdout_error = float(np.median(np.abs(y[~train]-predicted[~train])/y[~train])) if (~train).any() else None
    bootstrap = []
    rng = np.random.default_rng(1729)
    groups = np.unique(data[train,0]).astype(int)
    by_group = {group:np.flatnonzero(train&(data[:,0]==group)) for group in groups}
    for repeat in range(128):
        check_cancel(cancelled)
        indices = np.concatenate([by_group[group] for group in rng.choice(groups,len(groups),replace=True)])
        a,b = fit_line(x[indices],y[indices])
        if a>0:
            bootstrap.append([a,-b/a,1/a])
    confidence = np.quantile(bootstrap,[.025,.975],axis=0).T.tolist() if len(bootstrap)>=100 and len(groups)>=4 else None
    sensitivity = []
    for column,value in enumerate(cutoffs,5):
        a,b = fit_line(x[train],data[train,column])
        sensitivity.append({'cutoff_cycles_per_px':value,'slope_adu':a,
                            'effective_offset_adu':-b/a if a>0 else None})
    cutoff_change = max(abs(item['slope_adu']/slope-1) for item in sensitivity)
    time_blocks = []
    for block in range(4):
        selected = (data[:,0]>=block*len(starts)/4)&(data[:,0]<(block+1)*len(starts)/4)
        if np.count_nonzero(selected)>=12 and np.ptp(x[selected])>1e-8:
            a,b = fit_line(x[selected],y[selected])
            time_blocks.append({'block':block+1,'tiles':int(selected.sum()),'slope_adu':a,
                                'effective_offset_adu':-b/a if a>0 else None})
    issues = []
    if len(cutoffs)<2:
        issues.append('Choose a higher cutoff to compare at least two spectral bands.')
    if len(groups)<8:
        issues.append('Fewer than eight independent training pairs support the uncertainty estimate.')
    if r_squared is None or r_squared<.9 or relative_error>.15:
        issues.append('Noise variance is weakly predicted by mean intensity.')
    if holdout_error is None or holdout_error>.15:
        issues.append('The held-out frame pairs do not confirm a stable noise model.')
    if cutoff_change>.15:
        issues.append('The estimate changes substantially with spectral cutoff.')
    if confidence is None or (confidence[0][1]-confidence[0][0])/slope>.3:
        issues.append('The pair-bootstrap uncertainty is broad.')
    if time_blocks and max(abs(item['slope_adu']/slope-1) for item in time_blocks)>.2:
        issues.append('Different acquisition intervals suggest changing noise statistics.')
    lag2_slope = None
    if len(lag2_rows)>=12:
        lag2_data = np.asarray(lag2_rows)
        if np.ptp(lag2_data[:,0])>1e-8:
            lag2_slope,_ = fit_line(lag2_data[:,0],lag2_data[:,1])
            if abs(lag2_slope/slope-1)>.15:
                issues.append('One-frame and two-frame differences suggest temporal noise correlation.')
    effective_offset = -intercept/slope
    options = {'offset':effective_offset,'photons2adu':1/slope,'isemgain':False,
               'gainem':1.,'readoutnoise':0.,'quantumefficiency':1.}
    cumulative = histogram.cumsum()
    quantiles = {str(q):int(np.searchsorted(cumulative,max(1,float(cumulative[-1])*q))) for q in (0,.001,.01,.5,.99,.999,1)}
    current_stat = path.stat()
    if (current_stat.st_size,current_stat.st_mtime_ns)!=(original_stat.st_size,original_stat.st_mtime_ns):
        raise ValueError('The raw stack changed during analysis. Analyze the completed acquisition.')
    report = {'schema_version':1,'method':'adjacent-pair tiled Fourier noise reference',
              'created_utc':datetime.now(timezone.utc).isoformat(),
              'source':{'path':str(path),'size_bytes':path.stat().st_size,'mtime_ns':path.stat().st_mtime_ns,
                        'sample_sha256':digest.hexdigest(),
                        'sample_checksum_scope':'Selected first/second frame pixels in the calibration region',
                        **metadata},
              'sampling':{'pair_start_frames_1based':(starts+1).tolist(),'tile_size_px':size,
                          'skipped_initial_frames':skip_frames,
                          'region_percent':region,'bounds_xyxy_px':bounds,'accepted_tiles':len(rows),
                          'rejected_tiles':rejected,'cutoff_cycles_per_px':cutoff,
                          'lag2_extra_frames_1based':[int(index)+3 for group,index in enumerate(starts) if group%4==0 and index+2<count],
                          'excluded_pair_start_frames_1based':[int(starts[group])+1 for group in range(len(starts)) if group not in used_groups]},
              'intensity':{'sample_quantiles_adu':quantiles,'detected_clipping_ceiling_adu':ceiling,
                           'sample_fraction_at_ceiling':saturation},
              'fit':{'slope_adu':slope,'intercept_adu2':intercept,'r_squared':r_squared,
                     'median_relative_residual':relative_error,'holdout_relative_residual':holdout_error,
                     'effective_offset_adu':effective_offset,'effective_counts_per_adu':1/slope,
                     'confidence_95':dict(zip(('slope_adu','effective_offset_adu','effective_counts_per_adu'),confidence)) if confidence else None,
                     'cutoff_sensitivity':sensitivity,'time_blocks':time_blocks,'lag2_slope_adu':lag2_slope},
              'status':'reference_supported' if not issues else 'needs_review','issues':issues,
              'estimated_parameters':['offset','photons2adu'],
              'model_encoding_settings':{key:value for key,value in options.items() if key not in ('offset','photons2adu')},
              'thunderstorm_reference':options,
              'count_basis':'noise-equivalent effective counts',
              'interpretation':[
                  'The fitted model is variance_ADU2 = slope_ADU * mean_ADU + intercept_ADU2.',
                  'The effective offset equals physical offset minus read-noise variance divided by slope.',
                  'The scalar reference absorbs read noise and excess noise into effective counts.',
                  'Independent calibration establishes physical camera offset, read noise, EM gain and quantum efficiency.',
                  'A scalar estimate averages spatial camera response; per-pixel camera calibration uses dedicated maps.'],
              'references':[REFERENCE,'https://github.com/zitmen/thunderstorm/blob/master/src/main/java/cz/cuni/lf1/lge/ThunderSTORM/CameraSetupPlugIn.java']}
    return report, data


def reference_record(report):
    return {'schema_version':1,'method':report['method'],'count_basis':report['count_basis'],
            'source':{key:value for key,value in report['source'].items() if key not in ('path','description')},
            'source_filename':Path(report['source']['path']).name,
            'created_utc':report['created_utc'],'settings':report['thunderstorm_reference'].copy(),
            'estimated_parameters':report.get('estimated_parameters',['offset','photons2adu']).copy(),
            'model_encoding_settings':{key:value for key,value in report['thunderstorm_reference'].items() if key not in ('offset','photons2adu')},
            'sampling':report['sampling'],'intensity':report['intensity'],'fit':report['fit'],
            'status':report['status'],'issues':report['issues'],'references':report['references'],
            'current_settings_comparison':report.get('current_settings_comparison')}


def matches_settings(fields, record):
    if not isinstance(record,dict) or record.get('count_basis')!='noise-equivalent effective counts':
        return False
    settings = record.get('settings')
    if not isinstance(settings,dict) or set(settings)!= {'offset','photons2adu','isemgain','gainem','readoutnoise','quantumefficiency'}:
        return False
    try:
        enabled = fields.get('isemgain')
        if str(enabled).lower() != str(settings['isemgain']).lower():
            return False
        return all(np.isfinite(float(settings[key])) and np.isclose(float(fields.get(key)),float(settings[key]),rtol=1e-10,atol=1e-12)
                   for key in settings if key!='isemgain')
    except (TypeError,ValueError):
        return False


def compare_current_settings(data, fields):
    if str(fields.get('isemgain','false')).lower()=='true':
        return None
    try:
        offset = float(fields['offset'])
        sensitivity = float(fields['photons2adu'])
        read_noise = float(fields.get('readoutnoise') or 0)
        if sensitivity<=0:
            return None
    except (KeyError,TypeError,ValueError):
        return None
    selected = data[:,0].astype(int)%4==3
    if not selected.any():
        return None
    means,variances = data[selected,4],data[selected,-1]
    prediction = np.maximum(means-offset,0)/sensitivity+(read_noise/sensitivity)**2
    return {'camera_options':{'offset':offset,'photons2adu':sensitivity,'readoutnoise':read_noise,'isemgain':False},
            'comparison_model':'non-EM scalar shot noise plus read noise',
            'holdout_median_relative_variance_error':float(np.median(np.abs(prediction-variances)/variances))}


def save_report(folder, report, data):
    folder = Path(folder)
    folder.mkdir(parents=True,exist_ok=False)
    (folder/'camera-reference.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    cutoffs = report['fit']['cutoff_sensitivity']
    header = 'pair_index,frame_1based,left_px,top_px,weighted_mean_adu,'+','.join(
        f'variance_at_{item["cutoff_cycles_per_px"]:g}_cycles_px' for item in cutoffs)
    np.savetxt(folder/'camera-tiles.csv',data,delimiter=',',header=header,comments='',fmt='%.12g')
    fit = report['fit']
    lines = ['# Estimated offset and photons2adu', '', f'Source file: {report["source"]["path"]}', '',
             'Estimated parameters / 预估参数: offset (ADU), photons2adu (effective counts/ADU / 有效计数每 ADU).',
             'Model encoding settings / 模型编码设置: isemgain=false, gainEM=1, readoutnoise=0, quantumEfficiency=1.',
             '',
             'The reference uses noise-equivalent effective counts. Its scalar camera settings reproduce the fitted mean–variance relationship.',
             '', '| Field | Value |', '| --- | --- |',
             f'| Status | {report["status"]} |',
             f'| Effective offset (ADU) | {fit["effective_offset_adu"]:.8g} |',
             f'| Effective counts per ADU | {fit["effective_counts_per_adu"]:.8g} |',
             f'| R² | {fit["r_squared"]} |',
             f'| Held-out median relative residual | {fit["holdout_relative_residual"]} |',
             f'| Clipping ceiling (ADU) | {report["intensity"]["detected_clipping_ceiling_adu"]} |',
             f'| Fraction at ceiling | {report["intensity"]["sample_fraction_at_ceiling"]:.6g} |',
             '', '## Interpretation', '']
    lines.extend(f'- {text}' for text in report['interpretation'])
    if report['issues']:
        lines.extend(['','## Review findings','',*[f'- {text}' for text in report['issues']]])
    lines.extend(['','## ThunderSTORM reference','', 'Pixel size is supplied by the user. The settings below use an effective-count scale.','',
                  '```json',json.dumps(report['thunderstorm_reference'],indent=2),'```','',
                  '## Sources','',*[f'- [{url}]({url})' for url in report['references']]])
    (folder/'camera-reference.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('movie',type=Path)
    parser.add_argument('--output',type=Path,required=True,help='Fresh report directory')
    parser.add_argument('--pairs',type=int,default=48)
    parser.add_argument('--tile-size',type=int,default=128)
    parser.add_argument('--cutoff',type=float,default=.45)
    parser.add_argument('--skip-first-frames',type=int,default=0)
    args = parser.parse_args()
    result,points = analyze(args.movie,pairs=args.pairs,tile_size=args.tile_size,cutoff=args.cutoff,skip_frames=args.skip_first_frames,
                            notify=lambda message:print(message,flush=True))
    save_report(args.output,result,points)
    print(json.dumps({'status':result['status'],'fit':result['fit'],'output':str(args.output)},indent=2),flush=True)
