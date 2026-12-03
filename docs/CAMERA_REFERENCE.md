# Estimate ThunderSTORM offset and photons2adu

Select raw TIFF localization and ThunderSTORM, then open **Estimate offset / photons2adu…** or **预估 offset / photons2adu…**. Estimate the two parameters, inspect the scatter plot and diagnostics, and use **Apply to ThunderSTORM**. Pixel size follows the main workspace input. The reference and preset work with A MATLAB, A Python, and B Python.

## Meaning of the reference

The model is `V = a × mean_ADU + b`. The reference uses `photons2adu = 1/a` and effective `offset = -b/a`. This count scale incorporates read-noise and amplification-noise contributions. Independent calibration establishes the physical camera offset, read noise, EM gain, and quantum efficiency. The spectral noise principle follows Heintzmann and colleagues. [Method reference](https://arxiv.org/abs/1611.05654)

Only `offset` and `photons2adu` are estimated. The generated settings use `isemgain=false`, `gainEM=1`, `readoutnoise=0`, and `quantumEfficiency=1` to encode effective counts. These four values are model settings, not independent estimates of physical EM gain, read noise, or quantum efficiency. The dialog separates them from the two estimated values. The macro names and conversion are defined by ThunderSTORM. [Camera setup source](https://github.com/zitmen/thunderstorm/blob/master/src/main/java/cz/cuni/lf1/lge/ThunderSTORM/CameraSetupPlugIn.java)

| Field | Role in this reference | Unit or value |
| --- | --- | --- |
| `offset` | Estimated effective offset | ADU |
| `photons2adu` | Estimated effective conversion | Noise-equivalent counts/ADU |
| `isemgain` | Model setting | `false` |
| `gainEM` | Model setting | `1` |
| `readoutnoise` | Model setting | `0` |
| `quantumEfficiency` | Model setting | `1` |

中文：本入口只预估 `offset` 和 `photons2adu`；另外四项是噪声等效计数模型的设置，不是分别识别出的相机物理参数。

## Sampling and diagnostics

This MorSTORM implementation samples adjacent frame pairs throughout the stack. It measures high-frequency variance in their differences and a matching Hann-squared weighted mean in each tile. Differencing suppresses fixed spatial offsets. The current percentage crop applies to the sampled region.

Defaults are 48 pairs, 128-pixel tiles, and a radial cutoff of 0.45 cycles/pixel. Supported inputs include unsigned 8-bit and 16-bit single-channel TIFF stacks, compressed page stacks, and memory-mappable contiguous ImageJ stacks.

The datatype ceiling or a pronounced power-of-two ceiling pile-up identifies clipping. Tiles with more than 0.1% clipped or zero-valued pixels are excluded. The report records rejected tiles and fully excluded sampled pairs.

Three quarters of the pairs train a robust, heteroscedastic linear fit. The remaining pairs evaluate prediction error. Pair-level bootstrap resampling supplies a 95% statistical interval. Additional fits compare spectral cutoffs, time intervals, and one-frame versus two-frame differences.

The supported status requires at least eight training pairs, R² of at least 0.9, median training and held-out relative residuals at most 15%, and a bootstrap slope interval width at most 30% of the estimate. Cutoff and lag-two slope dependence above 15%, or time-block dependence above 20%, trigger review. These thresholds are diagnostic heuristics. Reports remain available for estimates requiring review. Application is enabled for a supported reference.

## Saved records

Each estimate creates a fresh folder under the workspace output parent.

- `camera-reference.json` records the source dimensions, sampled-pixel checksum, frame indices, crop, clipping, estimates, uncertainty, and diagnostics. `estimated_parameters` names the two estimated fields, and `model_encoding_settings` lists the four model settings.
- `camera-tiles.csv` contains the plotted observations.
- `camera-reference.md` explains the results and assumptions.
- Applying the reference saves `thunderstorm-reference-preset.json` for **Import preset…**.

Applied references are copied into the run parameter report, JSON snapshot, manifest, and `camera-reference.json`. Changing the camera values makes the earlier reference inactive. Restoring audit values clears it. The sampled checksum covers sampled pixel data, with source size, modification time, and the sampling schedule recorded separately.

## CLI

```powershell
.\.venv\Scripts\python.exe gui/camera_reference.py C:/data/movie.tif --output C:/results/camera-reference --pairs 48
```

The output folder must be new. The CLI writes the statistical report and reference settings. The desktop also creates a full portable preset using the selected workflow.
