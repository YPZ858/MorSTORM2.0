# Object measurements and localization records

Enable **Measure morphology** and open **Metrics & parameters…**, or **指标与参数…** in Chinese. Select individual measurements, **All metrics**, **Audit metrics**, or **Counts only**. The selection is shared by A MATLAB, A Python, and B Python and is included in presets.

MorphoLibJ computes the selected features on the XY label image. The 18 available groups are pixel count, area, Crofton perimeter, Euler number, circularity, bounding box, centroid, equivalent ellipse, ellipse elongation, convex area and convexity, maximum Feret diameter, oriented bounding box, oriented box elongation, geodesic diameter, tortuosity, largest inscribed disk, average thickness, and geodesic elongation. A group can produce several columns. Lengths use nm, areas use nm², and angles use degrees. [MorphoLibJ analyzer source](https://github.com/ijpb/MorphoLibJ/blob/master/src/main/java/inra/ijpb/measure/region2d/MorphometricFeatures2D.java)

## Find the localizations belonging to an object

| File | Contents |
| --- | --- |
| `morphology.csv` | Every retained object, selected measurements, `ObjectLabel`, and `LocalizationCount` |
| `labels.tif` | The object ID at each image pixel |
| `localization-objects.csv` | Every quantification row, 1-based `row_id`, `ObjectLabel`, zero-based `label_col` and `label_row`, frame, coordinates, and the other original table fields |
| `quantification-localizations.csv` | The complete ordered table entering quantification |
| `assignments.csv` | The compact `row_id,label` map |
| `measurement-columns.json` | Selected feature definitions, columns, units, and image calibration |
| `object-map.json` | Desktop image/table references, origins, pixel sizes, and assigned/background totals |

Match `ObjectLabel` to the same column in the measurement table or the integer pixel value in `labels.tif`. Filter the detailed table by this ID to retrieve an object's exact rows. ID 0 identifies background or an object removed by the area or border filter. These localizations remain in the map.

`LocalizationCount` counts the rows entering quantification. Each merged or linked row contributes one count. Its native `detections` or `len` metadata, when present, remains in the detailed table. The desktop checks every object's count against the assignments and verifies that assigned plus background rows cover the full input.

The calibrated association uses `col=floor((x_nm-ox)/p)` and `row=floor((y_nm-oy)/p)`, where `p` is the rendering pixel size and `(ox,oy)` is its origin. Cells have half-open boundaries. Cropped inputs use the restored original-image coordinates, and corrected inputs use drift-corrected coordinates.

## Find the input of a ThunderSTORM reconstruction

Desktop reconstructions save `reconstruction-localizations.csv` and `reconstruction.json`, including reconstruction-only runs. The table preserves the input fields and adds `ReconstructionRowID`, `ReconstructionCol`, and `ReconstructionRow`. The JSON gives the image, origin, pixel size, and renderer. The indices locate a point on the base reconstruction grid. Averaged shifted histograms distribute its intensity across pixels.

When morphology also runs, `object-map.json` lists the reconstruction and label grids. Their origins and pixel sizes can differ. Use the recorded calibration to relate the same XY position across the images.

## Consult and repeat the parameters

Desktop runs save `parameters.json`, `parameters.md`, and `parameters-preset.json` in the run folder and each per-file result folder. The Markdown report lists the submitted engine, modules, input, pixel calibration, crop, algorithm values, units, and fixed settings in English and Chinese. The JSON includes the run configuration and resolved panel defaults. Applied crop bounds are added after cropping. Failed and cancelled files retain the submitted parameters.

Use **Import preset…** with `parameters-preset.json` to repeat the algorithm settings and metric selection. Choose the new input and local software paths in the workspace.

## Configure direct Python or MATLAB analysis

Both packages and A MATLAB accept a `morphology.metrics` array in their existing JSON configuration.

```json
{
  "morphology": {
    "metrics": ["AREA", "PERIMETER", "CENTROID", "GEODESIC_DIAMETER", "MAX_INSCRIBED_DISK"]
  }
}
```

An empty array exports object IDs and localization counts only. Omitting the field uses the seven audit feature groups. Unknown or repeated names cause an error. Each package includes the full catalog in `shared/morphology-metrics.tsv`. Direct pipeline runs also save `parameters.json`, the detailed object/localization map, and column metadata.
