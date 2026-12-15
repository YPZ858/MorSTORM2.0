# Changelog

## Unreleased

- Removes cropped/trimmed raw TIFFs from final result folders. Working TIFFs live in a per-file system temporary directory and are cleaned after success, handled errors, cancellation and timeout; crop/frame metadata and cleanup status remain available, and folder resume does not require the temporary input.
- Adds an automatically saved bilingual **Java heap limit** control below **Fiji path**, defaulting to 50% of physical RAM with a 10–75% range and a GiB preview. A/B presets share the percentage; run parameters record the actual heap. External Fiji JVMs use the policy while A MATLAB's own JVM environment is preserved. Heap-only changes keep completed folder results reusable.
- Adds default-on folder resume through **Skip completed files (folder)** (`folder_skip_completed`). Matching successful files with valid outputs are reused as `skipped_complete` references; failed, interrupted and unprocessed files restart from the beginning of that file. Shared A/B presets, bilingual controls and separate reused counts are included. Single-file runs remain fresh, and the checkbox can force a complete rerun.
- Records input identity and hashed required-output inventories for reuse, validates compatible older TIFF/CSV successes using their saved input checksums, and checks Picasso YAML identity. Changed scientific settings or incomplete outputs require recalculation; timeout/error-continuation changes alone do not. Older output structural checks and external dependency changes remain explicit limits.
- Fixes the desktop Run loop for empty cleanup groups. Blank formulas skip only formula filtering; groups with no enabled operations preserve the input and report `no_op` without requiring native cleanup plugins.
- Adds bilingual ThunderSTORM cleanup formula guidance and includes the selected expression and native error summary in table-stage diagnostics.
- Adds independent, optional **Pre-drift cleanup** (`pre_drift_postfit`) and **Post-drift refinement** (`postfit`) panels for ThunderSTORM and Picasso. Both default to off; existing `postfit` presets retain their post-drift meaning.
- Checks available fitting intensity, width, and uncertainty fields immediately before drift. Invalid values fail the file with `fitting-quality.json` diagnostics instead of silently removing rows; coordinate-only tables remain supported.
- Reduces B MeanShift temporary allocations while preserving pair order, numerical reductions, and stopping rules. Adds pair preparation, iteration, precision, and solver progress to the desktop workspace.
- Adds a per-file timeout in minutes beside elapsed timing (`0` disables it), covering preflight, crop, and worker execution. Folder runs continue after `timed_out` files and retain available artifacts; global Stop cancels the whole batch. Blocked parent OS I/O observes the deadline at its next checkpoint.
- Adds **Continue after errors** beside the timeout (`continue_on_error`, default false). Ordinary failures retain their reasons and stop the batch with `stopped_on_error` unless enabled; remaining files are unstarted, not cancelled. Timeouts always continue independently of this option.
- Uses a shared writable `.morstorm-numba-cache` beside run folders unless a nonempty `NUMBA_CACHE_DIR` exists, avoiding restricted-installation cache probes and reusing compiled kernels without changing scientific parameters. Makes the workflow/input pane scrollable at 1050 × 740 while keeping timing visible on the right.
- Replaces ThunderSTORM free-text method names with native filter, detector, estimator, fitting-method, and visualization menus. Shows the selected modules' controls and native defaults. Gaussian filter sigma and initial PSF sigma can be set independently through a scoped native UI adapter.
- Adds a shared A/B initial-frame exclusion setting for single TIFFs and folders. Combines temporal trimming with percentage cropping, applies the exclusion to camera-reference sampling, and exports original frame numbers, including drift trajectories.
- Adds a bilingual assistant to estimate ThunderSTORM `offset` and `photons2adu`, using sampled pair differences and tiled Fourier noise statistics.
- Reports clipping, statistical uncertainty, held-out prediction error, spectral sensitivity, and temporal stability. Supported references can be applied to shared A/B settings and exported as presets.
- Separates the two estimates from four effective-count model settings in the interface, presets, reports, and manifests. Records the count basis and source diagnostics with run parameters. Camera offset accepts signed effective offsets.

## 0.6.0-rc.3

- Saves a readable bilingual parameter report, JSON snapshot, and reusable preset in desktop run folders and per-file results.
- Adds 18 selectable native MorphoLibJ 2D feature groups, audit defaults, and counts-only output across A MATLAB, A Python, and B Python.
- Handles empty measurement selections in MATLAB R2021a so counts-only output works for retained objects and empty segmentations.
- Links every object to full quantification input rows, calibrated label pixels, frame numbers, and localization metadata. Object counts are checked against the assignment table.
- Saves input localizations and pixel indices for each desktop ThunderSTORM reconstruction, including reconstruction-only runs.

## 0.6.0-rc.2

- Adds percentage-based XY cropping for raw TIFF images and stacks in single-file and folder mode. The same region applies to every frame, and localization coordinates use the original image origin. The result includes the cropped TIFF and the applied bounds.
- Adds an explicit localization-table import and native ThunderSTORM reconstruction. Localization, drift, post-fitting, reconstruction, and MorphoLibJ can run independently or in an ordered workflow.
- Adds native ThunderSTORM filtering, duplicate removal, density filtering, and merge. The Picasso panel exposes photon and precision filters and native Link.
- Adds a persistent Fiji path, Stop, Stop and exit, and an opt-in last-used parameter preset to the English and Chinese workspaces.

## 0.6.0-rc.1

- Adds bilingual parameter panels for Picasso, ThunderSTORM, MeanShift, NP-Cloud, RR-NP Cloud, AIM, and MorphoLibJ. Each panel shows units, active values, audited defaults, and fixed settings.
- Imports and saves shared schema-1 parameter presets. A and B use the same algorithm settings. Restore audit values reloads the original settings for the selected workflow.
- Exposes Picasso MLE tolerance, iteration limit, and Gaussian width model. ThunderSTORM accepts named settings and additional ImageJ macro options.

## 0.5.0-rc.1

- Consolidates the A and B runtimes, the English and Chinese Windows workspace, and shareable JSON profiles.
- Supports independent localization, drift correction and morphology, and all ordered stage combinations for files and folders.
- Ships native B MeanShift. B's NP-Cloud, RR-NP Cloud and AIM selection loads checksum-matched local providers.
- Adds synthetic reference data, CI for the Python packages, an artifact-only build workflow, dependency source locks and reproducibility notes.
- Moves workstation paths into ignored local settings and excludes experimental inputs, upstream binaries and local provider files from release artifacts.
