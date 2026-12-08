# MorSTORM

[简体中文](README.zh.md) · [Installation](docs/INSTALL.md) · [Validation](docs/VALIDATION.md) · [Release review](docs/RELEASE.md)

MorSTORM processes single-molecule localization microscopy data through TIFF localization with ThunderSTORM or Picasso, optional pre-drift cleanup, drift correction, optional post-drift refinement, reconstruction, and XY morphology with Fiji/MorphoLibJ. The bilingual desktop workspace supports individual modules, ordered combinations, single files and folders.

Each stage has an **Advanced…** button for the selected algorithm. The panels show units, current values, audit defaults, and fixed settings. Import, save, and restore controls let both variants use the same parameter preset. [Desktop setup and presets](docs/INSTALL.md#start-the-desktop-workspace)

ThunderSTORM now uses native method dropdowns with matching parameter controls. **Skip first frames** beside **Scope** excludes a chosen acquisition prefix before localization and camera-reference estimation. A/B presets retain this setting, and exported localization and drift tables retain original frame numbers. [ThunderSTORM menus and frame selection](docs/THUNDERSTORM_CONTROLS.md)

Use **Crop by percentage…** for raw TIFF inputs, or **Import localizations…** to reconstruct a CSV or HDF5 localization table with ThunderSTORM. **Pre-drift cleanup** and **Post-drift refinement** have independent ThunderSTORM quality, duplicate, density, and merge controls, or Picasso photon, precision, and native Link controls. Both stages default to off; existing `postfit` presets retain their post-drift position. The workspace saves the Fiji path and can save the last run’s parameter preset after completion. [Desktop controls](docs/INSTALL.md#start-the-desktop-workspace)

Before drift, invalid fitting intensity, width, or uncertainty values stop the file with counts in `fitting-quality.json`; rows are never silently discarded. B MeanShift reduces temporary allocations while retaining its numerical results, and reports pair preparation, iterations, and precision progress. **Per-file timeout (min)** beside the elapsed-time display defaults to `0` (off). A timed-out file retains available results and diagnostics, and folder mode always continues. **Continue after errors**, beside the timeout, defaults to off: ordinary errors stop the batch unless enabled. **Stop** cancels the whole batch. [Limits and input checks](docs/INSTALL.md#start-the-desktop-workspace)

![English MorSTORM desktop workspace](docs/images/workspace-en.png)

**Estimate offset / photons2adu…** estimates these two ThunderSTORM parameters from the raw stack on a noise-equivalent count scale, with clipping detection, uncertainty, and held-out noise checks. The other four camera fields encode this effective-count model; they are not separately estimated. Apply the reference to the shared A/B settings and save its provenance and preset. [Camera reference guide](docs/CAMERA_REFERENCE.md)

Open **Metrics & parameters…** to select MorphoLibJ measurements. Object tables include localization counts, and detailed maps link each object and reconstruction to its input rows. Result folders retain a readable parameter report and an importable preset. [Measurements and saved parameters](docs/MEASUREMENTS.md)

| Capability | Variant A | Variant B |
| --- | --- | --- |
| Entry point | MATLAB or Python | Python without MATLAB |
| MeanShift | Pinned author code, installed separately | Included native Python port |
| NP-Cloud and RR-NP Cloud | Pinned author code, installed separately | Optional checksum-verified local port |
| AIM | Pinned author code, installed separately | Optional checksum-verified local port |
| Morphology | Fiji/MorphoLibJ, installed separately | Same Fiji/MorphoLibJ backend |

The public candidate ships the MeanShift port and supports local installation of additional B providers. A new clone can run the synthetic MeanShift example without MATLAB, Java or microscope data. [Provider installation and scope](docs/LOCAL_PROVIDERS.md)

## Quick start on Windows

Run in PowerShell from the repository root using Python 3.10.

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c constraints-py310.txt ./MorSTORM-B ./MorSTORM-dual
.\.venv\Scripts\morstorm-b.exe MorSTORM-B/examples/drift-only.json
```

The example reads 960 synthetic localizations and writes the corrected table and drift to `results/b-demo/`. Use `--output` with a fresh directory to repeat it. Linux CLI users can use `python3.10 -m venv .venv` and `.venv/bin/` in place of `.venv/Scripts/`.

Install Fiji/MorphoLibJ for morphology, add ThunderSTORM to Fiji for its raw localization path, or install the optional Picasso dependency for Picasso raw localization. Save the local Fiji path, then double-click `Start-English.cmd` or `Start-Chinese.cmd`.

```powershell
.\.venv\Scripts\python.exe scripts/configure.py --fiji 'C:/path/to/Fiji.app'
```

Choose the modules, then select a file or folder. Include localization to start from TIFF. To start from a CSV or HDF5 table, select the required table-processing stages. Each file produces its own results, configuration and manifest. The folder report records failed and timed-out files, error reasons, and unstarted files. Ordinary errors stop processing by default; enable **Continue after errors** to proceed to the next file. Timeouts always continue independently of this setting. For A and for a fresh workstation, follow [Installation](docs/INSTALL.md).

Folder mode defaults to **Skip completed files (folder)** beside the timing controls. Select the same input folder and **Output parent** to reuse successful, intact results with matching input, engine, stages and scientific parameters. Failed, interrupted and unprocessed files start again from the beginning of that file. Uncheck the option to process every file again; single-file mode always creates a fresh run. New reports count reused files separately and link to their original results. [Folder resume and verification](docs/INSTALL.md#resume-folder-processing)

The presets are starting points from an audited acquisition. Use the actual camera scale, detection settings and frame segmentation for new data. Morphology measures the XY projection. The validation scope and weighted MeanShift finding are documented separately. [Validation](docs/VALIDATION.md)

This repository is a release candidate for the MorSTORM extension. The [original MorSTORM repository](https://github.com/YPZ858/MorSTORM) contains its own legacy code, manual and example data. Attribution and redistribution scope are listed in [THIRD_PARTY.md](THIRD_PARTY.md). Cite the project and the algorithms you use. [CITATION.cff](CITATION.cff)
