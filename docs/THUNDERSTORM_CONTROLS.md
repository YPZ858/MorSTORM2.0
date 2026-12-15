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

The workspace creates a working TIFF in the operating system's temporary directory, outside the result folder. It is named `raw-cropped.tif` for XY cropping or `raw-trimmed.tif` for temporal trimming alone. It remains available while this file is processed and is removed after success, failure, cancellation, or timeout once its worker processes have exited. Original input files remain intact. `raw-working-file.json` records cleanup status; `crop_applied` records that the working path is temporary and no longer retained. Forced termination of the whole application or a power interruption can leave an operating-system temporary directory behind. The retained stack must fit within the standard TIFF size limit of about 4 GiB. Percentage cropping and initial-frame exclusion are performed together in one pass.

中文：裁剪和跳帧产生的工作 TIFF 存在系统临时目录，不放入结果目录。每个文件成功、失败、中止或超时并退出工作进程后，程序会清理临时 TIFF。原始输入保持完整，裁剪范围、原始帧号和清理状态保存在参数及 `raw-working-file.json` 中。强制结束整个程序或断电可能遗留系统临时文件；工作期间仍需足够的临时磁盘空间。

## Java memory

Below **Fiji path**, **Java heap limit** sets the per-JVM heap ceiling as a percentage of this machine's physical RAM. The default is **50%**, with **10–75%** accepted. The preview shows physical RAM and the resulting GiB ceiling. Changes are saved locally on focus loss, Enter, or using the spin control, and the percentage travels with A/B presets. Old presets without this field use 50%. Each Java-based run records `java_memory_percent` and `java_memory_resolved` (physical bytes, heap MiB, and the actual `-Xmx` argument) in its configuration, parameter snapshot, and manifest. Pure Python workflows do not start a JVM or require memory detection.

This is a maximum heap, not an immediate reservation or a cap on total process/system memory. Leave room for Windows, Python, MATLAB and native buffers. For example, 16 GiB gives an 8 GiB ceiling at 50%; 64 GiB gives 32 GiB. A percentage can reduce the former fixed 10 GiB ceiling on smaller machines. ImageJ warns that allocating more than 75% of physical RAM may cause paging and poor performance; see [Memory & Threads](https://imagej.net/ij/docs/menus/edit.html#memory). A larger ceiling helps only when heap capacity was limiting the job.

The GUI's policy applies to ThunderSTORM localization, native table processing, reconstruction and MorphoLibJ in A MATLAB, A Python and B Python. Inherited heap-sizing flags in child JVM environments are replaced; unrelated JVM options are preserved. A MATLAB's own JVM startup settings are preserved while its external children receive the configured ceiling. Direct CLI invocations retain their existing environment-based configuration. Runtime memory settings do not invalidate completed folder results.

中文：**Fiji 路径**下方的 **Java 堆内存上限**默认为本机物理内存的 **50%**，可设为 **10–75%**，并显示实际 GiB 上限、自动保存。A/B 共用此比例；预设保存比例，实际运行参数另记本机内存及 `-Xmx`。这是单个 JVM 的堆上限，不是预先占满，也不是整个程序的总内存限制。小内存机器的 50% 可能低于旧版固定 10 GiB。A MATLAB 自身的 JVM 设置保持原样，外部 Fiji/Python 子进程使用所设上限。仅修改内存比例不会使已完成的文件夹结果失效。直接使用 CLI 时仍由启动环境设置 Java 内存。

The `raw_skip_frames` preset field stores the requested count. `crop_applied` records original and retained dimensions, original frame count, skipped count, and retained original frame range. ThunderSTORM CSV frame numbers remain one-based original frame numbers. Picasso HDF5 frame numbers retain their original zero-based convention, and its YAML describes the original image and frame dimensions. XY coordinates retain the original image origin.

For author-compatible drift routines, MorSTORM temporarily reindexes the retained localization timeline from its first observed localization. It maps the trajectory back to original frame numbers in `drift.csv` and records `original_frame_origin_1based`. Excluded frames have no inferred drift entries. Author segment and minimum-data requirements still apply to the retained localizations.

Camera-reference estimation uses the same initial-frame exclusion and the current XY crop. The estimate reports sampled original frame numbers. Skipping a known constant prefix does not establish the quality of the remaining frames: inspect any subsequent saturation and fitted-localization quality before quantification.

## Pre-drift and post-drift cleanup

**Pre-drift cleanup** runs before drift correction, and **Post-drift refinement** runs after it. Each has its own **Advanced…** panel, with independent ThunderSTORM quality expressions, duplicate removal, density filters, and merge settings. For Picasso, each panel provides photon and XY-precision bounds and native Link. The panels share the selected localization backend, or **Table backend** when fitting is off. Both stages are optional and off by default. Existing `postfit` presets retain their post-drift position; the new `pre_drift_postfit` section is separate. Cleanup can also run alone on an imported table.

**Filter expression** is a native ThunderSTORM table expression. For example, `intensity>0` compares every localization's intensity with zero; a number alone, such as `2000`, returns one scalar and the native filter refuses it. The example explains syntax and does not prescribe a scientific cutoff. Use column names without unit suffixes and thresholds in the imported table's units. Combine comparisons with single `&` or `|`; leave the field blank to skip formula filtering. The selected expression is saved in `pre-drift-settings.json` or `postfit-settings.json` and logged with the native error when processing fails.

A blank formula leaves any enabled duplicate removal, density filter or merge operation active. If every operation in a cleanup group is disabled, the group passes the input through unchanged and records `no_op` in its statistics. CSV bytes, or Picasso HDF5 and YAML bytes, are preserved in the group's separate output files. Run proceeds without reopening Advanced parameters, and no native Fiji/Picasso cleanup dependency is needed for this pass-through step. The fitting-quality check still runs before drift.

If fitting succeeded and cleanup failed, reuse the retained `localized.csv` as the input: disable **Fit TIFF movie**, select that CSV, and enable the desired cleanup, drift and morphology stages. This avoids fitting the movie again. Correct the formula before retrying; a syntax example alone does not establish that the table is suitable for drift.

Before drift, a numerical-validity check requires fitted intensity, width, and uncertainty fields to be finite and positive when present. Invalid rows fail the file with diagnostic counts in `fitting-quality.json`; they are not automatically discarded. Coordinate-only tables remain supported. Configure a quality filter explicitly to remove invalid fits, or skip a confirmed bad acquisition prefix. The pre-drift and post-drift result prefixes are `pre-drift` and `postfit`; each stage saves settings, a processing log, and row-count statistics.

B MeanShift now reports pair preparation, iterations, precision, and solving while reducing temporary allocations without changing its numerical results. **Per-file timeout (min)** beside elapsed timing defaults to `0` (off). A timed-out file retains available artifacts and folder processing always continues. The per-file budget covers preflight, crop, and worker execution, with checkpoint-based response for blocked parent OS I/O.

The adjacent **Continue after errors** checkbox defaults to off. Ordinary failures are recorded with their reasons and stop the batch as `stopped_on_error`, leaving the remaining files unstarted; enable it to continue after those failures. Timeouts always continue independently of the checkbox. **Stop** cancels the whole batch. See [desktop operation](INSTALL.md#start-the-desktop-workspace) for details.

## 中文操作

在定位器选择 ThunderSTORM 后，打开其 **高级参数…**。滤波器、检测器、估计器、拟合方法及定位渲染器均提供原版名称的下拉菜单。切换方法后只显示相应参数；**原版默认值** 对应当前方法的默认值。主界面的 **恢复审计参数** 仍恢复之前的实测预设。高斯滤波 sigma 与 PSF 初始 sigma 可以分别设置；三维像散估计器需要另选标定 YAML 文件。定位以批处理运行，保存重建 TIFF 请使用独立的重建模块。

在 **处理范围** 旁填写 **跳过开头帧数**。`0` 表示全部保留，`6` 表示从原始第 7 帧开始。单文件及文件夹模式均支持，A/B 使用同一预设。可与按比例裁剪同时使用。结果目录记录保留范围和帧映射，原始 TIFF 保留；定位表和漂移表输出原始帧号。漂移算法内部使用重新编号的时间轴，结果会映射回原帧号。相机参数预估也使用相同的跳帧范围。

**漂移前清理** 与 **漂移后精修** 各有独立的 **高级参数…** 面板，分别在漂移前、后运行，也可以单独处理导入表。ThunderSTORM 提供质量表达式、同帧去重、密度过滤和合并；Picasso 提供光子数、XY 定位精度过滤及原版 Link。两个阶段默认关闭，旧预设的 `postfit` 保留漂移后含义；漂移前设置保存在独立的 `pre_drift_postfit` 中。两个阶段分别输出 `pre-drift` 和 `postfit` 前缀的文件、设置、处理日志及行数统计。

**质量过滤表达式** 使用原版 ThunderSTORM 的表格表达式。例如 `intensity>0` 是逐点比较；只填 `2000` 得到一个数值，原版过滤器会拒绝。示例仅说明语法，不是推荐的科学阈值。列名不写单位后缀，阈值使用导入表的单位；多个条件用单个 `&` 或 `|` 连接。留空表示跳过表达式过滤。实际表达式保存在 `pre-drift-settings.json` 或 `postfit-settings.json`，处理失败时日志会显示表达式及原版错误摘要。

表达式留空时，已启用的去重、密度过滤和合并仍照常执行。如果整组操作都未启用，本组会原样传递输入，在独立结果文件中逐字节保留 CSV，或保留 Picasso HDF5 及 YAML，并记录 `no_op`。点击运行会直接继续，不再反复要求设置参数；此时本组无需调用 Fiji 或 Picasso。漂移前的拟合质量检查仍然有效。

若定位已完成而清理失败，可取消 **定位 TIFF 堆栈**，改选保留的 `localized.csv`，启用所需的清理、漂移及形态分析步骤，再修正表达式重试，无需重新定位整段 TIFF。

漂移前检查已有的拟合强度、宽度和定位不确定度字段，要求有限且大于零。异常定位会使文件失败，并在 `fitting-quality.json` 记录计数，不会自动删除。无质量字段的纯坐标表仍可使用。需要删除异常定位时，请显式配置漂移前质量过滤，或排除已确认异常的开头帧。B 版 MeanShift 在保持数值结果的同时减少临时分配，并报告配对、迭代、精度和求解进度。

用时显示旁的 **每文件超时（分钟）** 默认 `0`，表示关闭。计时覆盖预检、裁剪和后端运行；超时记为 `timed_out`，保留已有产物后始终继续下一个文件。父进程的操作系统读写若阻塞，只能在下一检查点响应超时，不提供硬实时保证。

旁边的 **报错后跳过并继续** 默认不勾选：普通错误记录失败原因后停止批次，状态为 `stopped_on_error`，其余文件记为未开始而非取消；勾选后继续处理下一个文件。超时始终继续，不受该选项影响。**中止** 会取消整个批次。[完整操作说明](INSTALL.md#start-the-desktop-workspace)
