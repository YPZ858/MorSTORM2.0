# Installation

## Supported setup

The pinned validation environment is Python 3.10 on Windows x64. B's core CLI has a Windows and Linux CI matrix. A's pinned author binaries and the desktop integration were tested on Windows with MATLAB R2021a and Fiji. AIM and MeanShift need the author MEX builds for the selected platform. The GUI needs Tk, which is included in the standard Windows Python installation. The GUI runs from the repository checkout.

## Create the Python environment

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c constraints-py310.txt ./MorSTORM-dual ./MorSTORM-B
```

To localize raw TIFF with Picasso, install the matching optional dependency. Already-localized Picasso HDF5 files can be read without the optional localizer.

```powershell
.\.venv\Scripts\python.exe -m pip install -c constraints-py310.txt './MorSTORM-B[picasso]'
```

## Configure Fiji and A

Install [Fiji](https://fiji.sc/) and enable the MorphoLibJ update site or install its plugin JAR. Install the [ThunderSTORM plugin](https://github.com/zitmen/thunderstorm) in the Fiji `plugins/` directory for ThunderSTORM fitting, post-fitting, or reconstruction. Enter or browse to the Fiji application folder at the top of the workspace. The workspace saves the path when you leave the field or press Enter. You can also configure the paths from the repository root.

```powershell
.\.venv\Scripts\python.exe scripts/configure.py --fiji 'C:/path/to/Fiji.app'
.\MorSTORM-dual\scripts\install_official.ps1
.\MorSTORM-dual\scripts\install_official.ps1 -VerifyOnly
.\.venv\Scripts\python.exe scripts/configure.py --matlab 'C:/path/to/MATLAB/bin/matlab.exe'
```

A's author installer contacts the upstream GitHub and Zenodo archives and checks the original file hashes. NP-Cloud's upstream archive is about 188 MB. `-TargetDir` can place the original releases elsewhere. If you use that option, pass the same directory to `scripts/configure.py --author-root`. These local settings are ignored by Git.

## Start the desktop workspace

Double-click `Start-English.cmd` or `Start-Chinese.cmd`, or run `python gui/app.py --lang en` from the configured environment. Select variant A or B at the top. Choose localization to start with a single-channel TIFF stack. With localization unchecked, select a localization table for cleanup, drift, reconstruction, and/or morphology. File folders are scanned at one level. Picasso multipart stacks should be exported as one stack per acquisition before using folder mode.

The left workflow/input pane scrolls vertically so all stages and hints remain accessible at 1050 × 740; timing stays visible on the right. Desktop workers default to a shared `.morstorm-numba-cache` beside the run folders, avoiding Picasso/Numba cache probes in restricted installation directories such as some Anaconda setups. Compiled kernels are reused across files and runs. A nonempty existing `NUMBA_CACHE_DIR` takes precedence. This changes cache placement, not scientific parameters.

左侧流程／输入面板可纵向滚动，在 1050 × 740 窗口中也能访问全部阶段和提示；右侧用时区域保持可见。桌面后端默认使用运行文件夹旁的共享 `.morstorm-numba-cache`，避免 Picasso/Numba 在受限安装目录（如部分 Anaconda 环境）中探测缓存，并跨文件、跨运行复用已编译内核。已有非空 `NUMBA_CACHE_DIR` 优先生效；此调整只改变缓存位置，不改变科学参数。

Use **Import localizations…** to select a ThunderSTORM CSV or a Picasso HDF5 and enable **ThunderSTORM reconstruction**. Enter the camera pixel size and set the reconstruction pixel size in its **Advanced…** panel. The original plugin writes `thunderstorm-reconstruction.tif`. The manifest records the XY origin in nm. For ThunderSTORM CSV with `x [px]` and `y [px]`, the camera pixel size converts XY to nm. A Z column labeled in nm retains its scale.

With **Fit TIFF movie** enabled, use **Crop by percentage…** beside the input field to keep a centered 75%, 50%, or 25% of the width and height, or enter custom XY edges as percentages from the top-left corner. The crop applies to every frame. Folder mode calculates the pixel bounds from each file’s dimensions. The result folder contains `raw-cropped.tif`, and the manifest records the requested percentages and the actual pixel bounds. Localization tables use the original image’s XY origin. Presets save the percentages for reuse. The cropped stack must fit within the standard TIFF size limit of about 4 GiB.

Use **Skip first frames** beside **Scope** to exclude an acquisition prefix before fitting. `0` keeps all frames; `6` starts from original frame 7. It applies per TIFF in folder mode and combines with percentage cropping. Results and camera-reference sampling retain original frame numbers. This setting is included in A/B presets. [Frame mapping and native ThunderSTORM menus](THUNDERSTORM_CONTROLS.md)

The workflow order is TIFF fitting → **Pre-drift cleanup** → drift correction → **Post-drift refinement** → ThunderSTORM reconstruction → MorphoLibJ. Select only the stages you need; cleanup can also run alone on an imported table. The two cleanup panels have independent settings and are off by default. `pre_drift_postfit` stores the pre-drift settings; existing `postfit` presets continue to run after drift. With TIFF fitting off, **Table backend** selects ThunderSTORM or Picasso for both panels. A/B share the settings.

Each ThunderSTORM cleanup panel offers a quality expression, same-frame duplicate removal, local density filtering, and merging, in that order. To recalculate uncertainty during Merge, the imported fitting table needs sigma, intensity in photons, and `bkgstd` in photons. New ThunderSTORM fits export these fields. Each Picasso panel accepts the HDF5 and its matching YAML, filters by photons and XY uncertainty, and offers the original Picasso Link. Enable desired operations in that stage's **Advanced…** panel. Pre-drift outputs use `pre-drift.csv` or `pre-drift.hdf5` plus `pre-drift.yaml`; post-drift outputs use the `postfit` prefix. Each stage retains its settings, processing log, and row-count statistics.

The ThunderSTORM filter expression is optional. Leaving it blank skips formula filtering while other enabled operations remain active. With all cleanup operations disabled, Run continues and copies the table and any Picasso YAML unchanged to the stage output; statistics record `no_op`. The workspace also shows that no operations are enabled. You do not need to enter a formula to start a run. See [formula syntax and retrying completed fits](THUNDERSTORM_CONTROLS.md#pre-drift-and-post-drift-cleanup).

ThunderSTORM 的质量过滤表达式可留空：此时跳过表达式过滤，其余已启用的操作照常运行。清理组内全部操作关闭时，点击运行会直接继续，将定位表及 Picasso YAML 原样复制到该组结果文件，并记录 `no_op`；界面也会提示未启用操作。不必为了启动任务而填写表达式。

Immediately before drift, MorSTORM checks fitting intensity, width, and uncertainty fields when present. Nonfinite or nonpositive values fail the file and write column and row counts to `fitting-quality.json`. The check never silently removes rows and does not impose a physical PSF-width or photon threshold. Coordinate-only tables remain supported. Set an explicit pre-drift quality filter or skip a confirmed bad acquisition prefix, then inspect the retained data. B MeanShift reduces temporary allocations while preserving numerical reductions and stopping rules. Its execution log reports pair preparation, iteration counts, precision calculation, and solving; these counters help distinguish computation from a stalled process.

Set **Per-file timeout (min)** beside the batch and current-file elapsed times. The default `0` disables the limit; a positive value sets a separate budget for each file, including input preflight, hashing, TIFF crop/trim, and worker stages. At expiry the workspace stops the worker, records `timed_out` with elapsed time in the file manifest and `batch-report.json`, and always continues to the next file in folder mode, regardless of **Continue after errors**. Already-written outputs and diagnostics remain available; an incomplete crop/trim TIFF is removed. A blocked operating-system read/write in the parent process can respond only at the next checkpoint, so the deadline is not a hard real-time guarantee.

The adjacent **Continue after errors** checkbox defaults to off (`continue_on_error: false` in presets). An ordinary file error is recorded as `failed` with its reason. With the checkbox off, the batch stops at that error with status `stopped_on_error`; remaining files count as unstarted, not cancelled. Enable it to continue to the next file after ordinary failures. It does not change timeout behavior or global cancellation.

Use **Stop** to cancel the whole active batch, including the current file; it does not skip only that file. The batch report distinguishes complete, failed, timed-out, cancelled, and unstarted files. **Exit** offers to stop an active job before closing. After a batch with a completed file, choose whether to save its parameters. **Load last parameters** reopens the saved preset, including stage selections and algorithm settings.

Use **Advanced…** beside an enabled stage to open the panel for the selected algorithm. The **Audit default** column shows the preset used in the original validation and the adapter defaults for options omitted by that preset. ThunderSTORM uses native method dropdowns and shows the selected methods' controls with a **Native default** column. Its additional-options fields accept plugin-specific macro settings. The main **Restore audit values** button restores the validated preset. [Menu choices and parameter behavior](THUNDERSTORM_CONTROLS.md)

**Save preset as…** writes a schema-1 JSON file with the selected stages and algorithm settings. **Import preset…** accepts these files, the templates under `profiles/`, and compatible `run-config.json` files from earlier GUI runs. The workspace uses its own dependency paths and its current A/B selection. Select the input file or folder for the new run in the main window. **Restore audit values** reloads the audit settings for the selected workflow and clears custom edits across the panels.

For a local Fiji test using the synthetic CSV, select B and MeanShift, uncheck localization, select `MorSTORM-B/examples/demo_thunderstorm.csv`, set the camera pixel to `160` and the MeanShift time bins to `8`. Morphology uses Fiji if selected. Each run writes a fresh result directory under the chosen parent.

## Resume folder processing

**Skip completed files (folder)** is on by default beside the elapsed-time and timeout controls. It is saved as `folder_skip_completed` in the shared A/B preset. Single-file mode always processes the selected file as a new run.

To continue a folder task after stopping or restarting the workspace:

1. Select the same input folder and the same **Output parent** used previously. The workspace searches earlier batch folders directly under that parent.
2. Keep the intended engine, stages and scientific settings. Only files with a successful completion record, matching input identity and settings, and valid required outputs are reused. Camera/localization settings, crop, excluded initial frames, drift method and parameters, selected measurements, or stage changes cause a fresh calculation when they affect the workflow. Changing the timeout or **Continue after errors** alone does not invalidate completed results.
3. Run with **Skip completed files (folder)** enabled. Successful matches are recorded as `skipped_complete` with `reused_from` pointing to the original result folder. **Open file result** opens that folder. Failed, timed-out, cancelled, interrupted and unstarted files run again from the beginning of that file. Enable **Continue after errors** too if a recurring failed file should not stop the remaining work.

Each attempt creates its own batch folder and report. Completed and reused counts are separate. Reuse keeps the original tables/images in place and writes a reference rather than copying large results; retain those original result folders. Turn the checkbox off to force recalculation of every input. This is file-level resume; a partially finished localization or drift algorithm is not resumed from an internal checkpoint.

New successful runs store input identity and a hashed inventory of required result tables, images and reports. Unchanged file statistics allow fast reuse checks; changed timestamps can be checked against the saved content hashes. Eligible earlier TIFF/CSV runs without the new identity record can still be reused after verifying their existing full input checksum, so the first resume may need to read each large input once. Later reuse records cache the verified identity. Older HDF5 runs without evidence for the matching YAML are recomputed. Legacy outputs get structural validation; without a prior output inventory, a CSV shortened exactly at a valid row boundary cannot always be detected cheaply.

The scientific-settings comparison does not fingerprint the contents of external plugins, provider code or calibration files. After changing those dependencies, disable skipping for a deliberate fresh calculation.

**中文：** 用时／超时设置旁的 **跳过已完成文件（文件夹）** 默认开启，A/B 预设通过 `folder_skip_completed` 保存此选项；单文件模式始终重新处理。续跑时选择原来的输入文件夹和 **结果父目录**，保持所需的引擎、模块及科学参数。程序只复用输入身份、参数和必需产物均通过核对的成功文件；相机／定位参数、裁剪、跳帧、漂移方法及指标等影响流程的设置变化会重新计算，单独修改超时或“报错后跳过并继续”不会作废成功结果。

每次任务仍创建新批次目录，以 `skipped_complete` 和 `reused_from` 记录复用来源，分别统计新完成和复用数量；打开当前文件结果会进入原结果目录。请保留这些原目录，复用时不复制大型结果。失败、超时、中止、中断和未处理文件均从该文件开头重跑；这不是算法内部断点恢复。需要跳过仍会报错的文件继续后续任务时，同时勾选 **报错后跳过并继续**。取消“跳过已完成文件”可强制全部重算。

新结果保存输入身份及产物校验信息，通常可快速核对。兼容的旧 TIFF／CSV 结果首次续跑需要读取原输入验证旧校验和，之后可使用缓存身份；缺少 YAML 校验证据的旧 HDF5 会重算。旧结果缺少产物清单时仅做结构核对，不能廉价排除所有整行截断情形。外部插件、提供器或标定文件内容更新后，应关闭跳过选项主动重算。

## Java heap and working TIFFs

The GUI's **Java heap limit** control is directly below **Fiji path**. It defaults to 50% of physical RAM, accepts 10–75%, previews the actual GiB limit, and saves automatically. A/B presets share the percentage. Java-based runs record the resolved heap in their result parameters; MATLAB's own JVM is kept separate. Cropped/trimmed raw TIFFs are short-lived working files in the system temporary directory and are removed after each file, including handled failures, stops and timeouts. Keep enough free space in the temporary directory during processing. See [input and memory controls](THUNDERSTORM_CONTROLS.md#java-memory).

中文：**Fiji 路径**下方可设置 **Java 堆内存上限**，默认物理内存的 50%，范围 10–75%，自动保存并显示实际 GiB。A/B 共享比例，结果参数记录实际生效值。裁剪／跳帧 TIFF 放在系统临时目录，每个文件结束后清理，不占用最终结果目录；处理中仍需临时磁盘空间。原始输入不受影响。

## Use the CLI and MATLAB

`morstorm` is A's Python CLI and `morstorm-b` is B's CLI. Both accept a schema-1 JSON configuration. Use the complete examples in each package, or copy a template under `profiles/` and enter the dataset and dependency paths. JSON paths are relative to the config directory. GUI settings apply to the GUI, while direct CLI configs carry their own `morphology.fiji_dir`, `localization.fiji_dir` and `drift.official` settings.

```powershell
.\.venv\Scripts\morstorm-b.exe MorSTORM-B/examples/drift-only.json --output ../../results/b-repeat
```

For direct A MATLAB, add `MorSTORM-dual/matlab` to the MATLAB path and call `morstorm.run(configPath)`. A MATLAB's Picasso localizer needs `localization.python_executable` pointing to a Python environment with `morstorm` and `picassosr` installed. Set an absolute `drift.official.root` and `drift.official.matlab_executable` if running an A JSON outside the usual project layout.

Use the GUI modules when only localization or morphology is needed. Their per-file `run-config.json` records the chosen stage list and resolved input paths. For B NP-Cloud and AIM, see [local providers](LOCAL_PROVIDERS.md).
