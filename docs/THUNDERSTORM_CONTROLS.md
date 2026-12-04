# ThunderSTORM menus and initial-frame selection

The English and Chinese workspaces share the same settings across A MATLAB, A Python and B Python.

## Native method menus

Open **Advanced…** beside **Fit TIFF movie** with ThunderSTORM selected. The menu names and parameter defaults follow the original ThunderSTORM 1.3 modules. The panel shows only the controls relevant to the selected methods. **Native default** is the selected module's upstream default; **Restore audit values** in the main workspace restores the previously validated MorSTORM preset.

| Menu | Available choices |
| --- | --- |
| Filter | Wavelet B-Spline, Averaging (Box), Difference of averaging, Gaussian, Lowered Gaussian, Difference-of-Gaussians, Median, No filter |
| Detector | Local maximum, Centroid of connected components, Non-maximum suppression |
| Estimator | Integrated Gaussian, Gaussian, Elliptical Gaussian (3D astigmatism), Radial symmetry, Centroid of local neighborhood, No estimator |
| Gaussian fitting method | Least squares, Weighted Least squares, Maximum likelihood |
| Analysis renderer (batch) | No Renderer, Histograms, Averaged shifted histograms, Normalized Gaussian, Scatter plot |

Changing the filter exposes its own width, kernel, or median-pattern controls. The corresponding filter variable in the threshold expression is updated when it matches the previous filter variable; review the resulting threshold before applying it. Selecting another estimator exposes its fitting controls. The astigmatic 3D estimator requires an existing ThunderSTORM calibration YAML file. Multi-emitter controls appear when enabled. Rendering controls include the selected renderer's magnification, update interval, and relevant XY/Z settings. Localization runs in batch mode; use the separate reconstruction stage to save a reconstruction TIFF.

The original Gaussian and Lowered Gaussian macro modules share the key `sigma` with the Gaussian PSF estimator. MorSTORM scopes the filter width as `filterwidth`, then delegates to the original filter UI and original filter implementation. This keeps the two widths independent. The runtime options file records the scoped service name, and the upstream protocol records the actual filter and fitting values. Other method parameters use native macro keys. Free-form additional options remain available for plugin-specific parameters; named controls take precedence through explicit duplicate validation.

The menu catalog comes from the upstream module interfaces and the installed original plugin's parameter trackers. See the [upstream filters](https://github.com/zitmen/thunderstorm/tree/master/src/main/java/cz/cuni/lf1/lge/ThunderSTORM/filters/ui) and [estimators](https://github.com/zitmen/thunderstorm/tree/master/src/main/java/cz/cuni/lf1/lge/ThunderSTORM/estimators/ui).

## Skip first frames

With **Fit TIFF movie** enabled, enter a nonnegative integer in **Skip first frames**, beside **Scope**. The default `0` keeps every frame. For example, `6` retains original frames 7 through the final frame. The same count applies separately to each TIFF in folder mode. A file that would become empty fails with an explicit message.

The workspace writes a working TIFF in the result folder. With XY cropping it is `raw-cropped.tif`; with only temporal trimming it is `raw-trimmed.tif`. Original input files remain intact. The retained stack must fit within the standard TIFF size limit of about 4 GiB. Percentage cropping and initial-frame exclusion are performed together in one pass. Cancellation removes the incomplete working file.

The `raw_skip_frames` preset field stores the requested count. `crop_applied` records original and retained dimensions, original frame count, skipped count, and retained original frame range. ThunderSTORM CSV frame numbers remain one-based original frame numbers. Picasso HDF5 frame numbers retain their original zero-based convention, and its YAML describes the original image and frame dimensions. XY coordinates retain the original image origin.

For author-compatible drift routines, MorSTORM temporarily reindexes the retained localization timeline from its first observed localization. It maps the trajectory back to original frame numbers in `drift.csv` and records `original_frame_origin_1based`. Excluded frames have no inferred drift entries. Author segment and minimum-data requirements still apply to the retained localizations.

Camera-reference estimation uses the same initial-frame exclusion and the current XY crop. The estimate reports sampled original frame numbers. Skipping a known constant prefix does not establish the quality of the remaining frames: inspect any subsequent saturation and fitted-localization quality before quantification.

## 中文操作

在定位器选择 ThunderSTORM 后，打开其 **高级参数…**。滤波器、检测器、估计器、拟合方法及定位渲染器均提供原版名称的下拉菜单。切换方法后只显示相应参数；**原版默认值** 对应当前方法的默认值。主界面的 **恢复审计参数** 仍恢复之前的实测预设。高斯滤波 sigma 与 PSF 初始 sigma 可以分别设置；三维像散估计器需要另选标定 YAML 文件。定位以批处理运行，保存重建 TIFF 请使用独立的重建模块。

在 **处理范围** 旁填写 **跳过开头帧数**。`0` 表示全部保留，`6` 表示从原始第 7 帧开始。单文件及文件夹模式均支持，A/B 使用同一预设。可与按比例裁剪同时使用。结果目录记录保留范围和帧映射，原始 TIFF 保留；定位表和漂移表输出原始帧号。漂移算法内部使用重新编号的时间轴，结果会映射回原帧号。相机参数预估也使用相同的跳帧范围。
