function morstorm_gui_stages(path)
% Invoke the released A MATLAB functions for only the requested modules.
cfg = jsondecode(fileread(path));
folder = cfg.output_dir;
inp = cfg.input;
loaded = false;
result = struct();
for k = 1:numel(cfg.modules)
    module = cfg.modules{k};
    fprintf('::morstorm-stage::%s\n', module);
    if strcmp(module, 'localize')
        if isfield(cfg, 'crop_applied'), inp.path = cfg.crop_applied.working_tiff; end
        localized = morstorm.localize(inp, cfg.localization, folder);
        if isfield(cfg, 'crop_applied')
            morstorm.process({cfg.table_python,fullfile(fileparts(mfilename('fullpath')),'raw_crop.py'), ...
                path,localized.path},fullfile(folder,'crop-coordinates.log'),600);
        end
        fields = fieldnames(localized);
        for i = 1:numel(fields)
            name = fields{i};
            inp.(name) = localized.(name);
        end
        [~,name,extension] = fileparts(inp.path);
        result.localization = struct('backend',cfg.localization.backend,'output',[name extension]);
    end
    if any(strcmp(module, {'pre_drift_postfit','postfit','reconstruct'}))
        prefix = module;
        if strcmp(module,'pre_drift_postfit'), prefix = 'pre-drift'; end
        inputFile = fullfile(folder,[prefix '-source.json']);
        save_json(inputFile,inp);
        morstorm.process({cfg.table_python,fullfile(fileparts(mfilename('fullpath')),'table_stages.py'), ...
            module,inputFile,path,folder},fullfile(folder,[prefix '-worker.log']),3700);
        stage = jsondecode(fileread(fullfile(folder,[prefix '-result.json'])));
        inp = stage.input;
        result.(module) = stage.metadata;
        if any(strcmp(module, {'pre_drift_postfit','postfit'})), loaded = false; end
    end
    if ~loaded
        [t, metadata] = morstorm.read_localizations(inp.path, inp);
        axes = intersect({'x_nm','y_nm','z_nm'}, t.Properties.VariableNames, 'stable');
        loaded = true;
    end
    if strcmp(module, 'drift')
        reportPath = fullfile(folder,'fitting-quality.json');
        morstorm.process({cfg.table_python,fullfile(fileparts(mfilename('fullpath')),'input_quality.py'), ...
            inp.path,'--report',reportPath},fullfile(folder,'fitting-quality.log'),600);
        result.fitting_quality = jsondecode(fileread(reportPath));
        frameOffset = 0;
        if (isfield(cfg,'raw_skip_frames') && cfg.raw_skip_frames > 0) || any(strcmp(cfg.modules,'pre_drift_postfit'))
            frameOffset = min(t.frame)-1;
        end
        driftTable = t;
        driftTable.frame = driftTable.frame-frameOffset;
        [curve, result.drift] = morstorm.estimate_drift(driftTable, cfg.drift);
        result.drift.original_frame_origin_1based = frameOffset+1;
        t{:,axes} = double(t{:,axes}) - curve(driftTable.frame,:);
        writetable(t, fullfile(folder,'corrected.csv'));
        thunder = t(:,[{'frame'},axes]);
        thunder.Properties.VariableNames = [{'frame'},cellfun(@(a)[a(1),' [nm]'],axes,'UniformOutput',false)];
        writetable(thunder, fullfile(folder,'thunderstorm.csv'));
        if strcmp(metadata.format,'picasso')
            morstorm.write_picasso(t,metadata,folder);
            inp = struct('path',fullfile(folder,'picasso_corrected.hdf5'),'format','picasso', ...
                'pixel_size_nm',cfg.drift.pixel_size_nm);
        else
            inp = struct('path',fullfile(folder,'corrected.csv'),'format','csv', ...
                'pixel_size_nm',cfg.drift.pixel_size_nm);
        end
        drift = array2table([(1:size(curve,1))'+frameOffset,curve], 'VariableNames',[{'frame'},strcat('d',axes)]);
        writetable(drift,fullfile(folder,'drift.csv'));
    elseif strcmp(module, 'morphology')
        [image, rendering] = morstorm.render(t,cfg.render);
        morstorm.write_tiff(fullfile(folder,'density.tif'),image);
        writetable(t(:,{'x_nm','y_nm'}),fullfile(folder,'coordinates.csv'));
        writetable(t,fullfile(folder,'quantification-localizations.csv'));
        save_json(fullfile(folder,'render.json'),rendering);
        result.render = rendering;
        result.morphology = morstorm.morphology(folder,rendering,cfg.morphology);
    end
end
result.localizations = height(t);
result.last_frame = max(t.frame);
save_json(fullfile(folder,'stage-result.json'),result);
end

function save_json(path,value)
f = fopen(path,'w','n','UTF-8');
assert(f>=0,'Could not open %s',path);
close_file = onCleanup(@()fclose(f));
fprintf(f,'%s',jsonencode(value));
end
