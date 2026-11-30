import ij.IJ;
import ij.ImagePlus;
import ij.measure.Calibration;
import ij.measure.ResultsTable;
import ij.plugin.filter.GaussianBlur;
import ij.process.ByteProcessor;
import ij.process.FloatProcessor;
import ij.process.ImageProcessor;
import inra.ijpb.binary.BinaryImages;
import inra.ijpb.measure.region2d.MorphometricFeatures2D;
import inra.ijpb.measure.region2d.MorphometricFeatures2D.Feature;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** Shared, headless MorphoLibJ engine. All input/output distances use nm.
 * Usage: density.tif output_dir pixel_nm origin_x origin_y sigma_px threshold
 *        connectivity min_area_nm2 exclude_border coordinates.csv [metrics]
 * Histogram cell (col,row) covers [origin+index*pixel, origin+(index+1)*pixel).
 */
public final class MorstormMorphology {
    private static void require(boolean ok, String message) {
        if (!ok) throw new IllegalArgumentException(message);
    }
    public static void main(String[] a) {
        // ImageJ progress listeners can start AWT helper threads even headlessly.
        // This is a dedicated CLI process, so terminate after all files are closed.
        try {
            if (a.length > 0 && "--base64".equals(a[0])) {
                String[] decoded = new String[a.length - 1];
                for (int i = 0; i < decoded.length; i++) decoded[i] = new String(Base64.getDecoder().decode(a[i+1]), StandardCharsets.UTF_8);
                a = decoded;
            }
            run(a); System.exit(0);
        }
        catch (Throwable e) { e.printStackTrace(System.err); System.exit(1); }
    }
    static void run(String[] a) throws Exception {
        require(a.length == 11 || a.length == 12, "Expected 11 or 12 arguments; see source header");
        Map<String, String[]> catalog = metricCatalog();
        List<String> metrics = new ArrayList<>();
        if (a.length == 11) {
            for (Map.Entry<String, String[]> entry : catalog.entrySet())
                if ("1".equals(entry.getValue()[7])) metrics.add(entry.getKey());
        } else if (!a[11].isEmpty()) {
            for (String name : a[11].split(",", -1)) {
                require(catalog.containsKey(name) && !metrics.contains(name), "Invalid or repeated metric: " + name);
                Feature.valueOf(name); // Verify support in the installed MorphoLibJ.
                metrics.add(name);
            }
        }
        Path out = Paths.get(a[1]); Files.createDirectories(out);
        double pixel = Double.parseDouble(a[2]), ox = Double.parseDouble(a[3]), oy = Double.parseDouble(a[4]);
        double sigma = Double.parseDouble(a[5]), threshold = Double.parseDouble(a[6]), minArea = Double.parseDouble(a[8]);
        int connectivity = Integer.parseInt(a[7]); boolean excludeBorder = Boolean.parseBoolean(a[9]);
        require(Double.isFinite(pixel) && pixel > 0 && Double.isFinite(ox) && Double.isFinite(oy), "Invalid calibration");
        require(Double.isFinite(sigma) && sigma >= 0 && Double.isFinite(threshold) && threshold > 0 && Double.isFinite(minArea) && minArea >= 0, "Invalid segmentation parameters");
        require(connectivity == 4 || connectivity == 8, "Connectivity must be 4 or 8");
        ImagePlus input = IJ.openImage(a[0]);
        require(input != null && input.getStackSize() == 1, "A single XY density image is required");
        FloatProcessor density = input.getProcessor().convertToFloatProcessor();
        int width = density.getWidth(), height = density.getHeight();
        for (int i = 0; i < width * height; i++) require(Float.isFinite(density.getf(i)) && density.getf(i) >= 0, "Invalid density pixel");
        if (sigma > 0) new GaussianBlur().blurGaussian(density, sigma, sigma, 0.0002);
        ByteProcessor mask = new ByteProcessor(width, height);
        for (int i = 0; i < width * height; i++) if (density.getf(i) >= threshold) mask.set(i, 255);
        ImageProcessor labels = BinaryImages.componentsLabeling(mask, connectivity, 32);
        int max = 0;
        for (int i = 0; i < width * height; i++) max = Math.max(max, (int)labels.getf(i));
        require(max < 16777216, "Too many labels for exact float32 label TIFF");
        int[] counts = new int[max + 1]; boolean[] border = new boolean[max + 1];
        for (int y = 0; y < height; y++) for (int x = 0; x < width; x++) {
            int id = (int)labels.getf(x,y); counts[id]++;
            if (x == 0 || y == 0 || x == width-1 || y == height-1) border[id] = true;
        }
        int[] remap = new int[max + 1]; int objects = 0;
        for (int id = 1; id <= max; id++)
            if (counts[id] * pixel * pixel >= minArea && !(excludeBorder && border[id])) remap[id] = ++objects;
        for (int i = 0; i < width * height; i++) {
            int id = remap[(int)labels.getf(i)]; labels.setf(i, id); mask.set(i, id > 0 ? 255 : 0);
        }
        Calibration cal = new Calibration(); cal.pixelWidth = pixel; cal.pixelHeight = pixel; cal.setUnit("nm");
        // TIFF/ImageJ uses origin in pixel indices. MorphoLibJ instead adds
        // xOrigin/yOrigin as physical offsets. Measure with zero origin below,
        // then translate position columns explicitly, keeping TIFF calibration valid.
        cal.xOrigin = -ox / pixel; cal.yOrigin = -oy / pixel;
        ImagePlus labelImage = new ImagePlus("MorSTORM labels", labels); labelImage.setCalibration(cal);
        ImagePlus maskImage = new ImagePlus("MorSTORM mask", mask); maskImage.setCalibration(cal);
        ImagePlus blurred = new ImagePlus("MorSTORM density", density); blurred.setCalibration(cal);
        require(IJ.saveAsTiff(labelImage, out.resolve("labels.tif").toString()), "Could not save label TIFF");
        require(IJ.saveAsTiff(maskImage, out.resolve("mask.tif").toString()), "Could not save mask TIFF");
        require(IJ.saveAsTiff(blurred, out.resolve("density_smoothed.tif").toString()), "Could not save density TIFF");
        long[] locCounts = new long[objects + 1];
        try (BufferedReader r = Files.newBufferedReader(Paths.get(a[10]), StandardCharsets.UTF_8);
             BufferedWriter w = Files.newBufferedWriter(out.resolve("assignments.csv"), StandardCharsets.UTF_8)) {
            require("x_nm,y_nm".equals(r.readLine()), "coordinates.csv needs x_nm,y_nm header");
            w.write("row_id,label\n"); String line; long row = 0;
            while ((line = r.readLine()) != null) {
                String[] xy = line.split(","); require(xy.length == 2, "Invalid coordinate row");
                double x = Double.parseDouble(xy[0]), y = Double.parseDouble(xy[1]);
                require(Double.isFinite(x) && Double.isFinite(y), "Nonfinite coordinate");
                int col = (int)Math.floor((x - ox) / pixel), rr = (int)Math.floor((y - oy) / pixel);
                int id = col >= 0 && col < width && rr >= 0 && rr < height ? (int)labels.getf(col,rr) : 0;
                locCounts[id]++; w.write((++row) + "," + id + "\n");
            }
        }
        if (objects == 0) {
            List<String> headings = new ArrayList<>(Collections.singletonList("Label"));
            for (String name : metrics) headings.addAll(Arrays.asList(catalog.get(name)[4].split(";")));
            headings.add("ObjectLabel"); headings.add("LocalizationCount");
            Files.write(out.resolve("morphology.csv"), (String.join(",", headings) + "\n").getBytes(StandardCharsets.UTF_8));
        } else {
            MorphometricFeatures2D features = new MorphometricFeatures2D();
            for (String name : metrics) features.add(Feature.valueOf(name));
            ImagePlus measurementImage = new ImagePlus("Measurement labels", labels);
            Calibration local = new Calibration(); local.pixelWidth = pixel; local.pixelHeight = pixel; local.setUnit("nm");
            measurementImage.setCalibration(local);
            ResultsTable result = features.computeTable(measurementImage);
            result.setPrecision(12);
            for (int row = 0; row < result.size(); row++) {
                int id = Integer.parseInt(result.getLabel(row));
                for (String name : metrics) {
                    String[] spec = catalog.get(name);
                    for (String column : spec[5].split(";"))
                        if (!column.isEmpty()) result.setValue(column, row, result.getValue(column, row) + ox);
                    for (String column : spec[6].split(";"))
                        if (!column.isEmpty()) result.setValue(column, row, result.getValue(column, row) + oy);
                }
                result.setValue("ObjectLabel", row, id);
                result.setValue("LocalizationCount", row, locCounts[id]);
            }
            result.save(out.resolve("morphology.csv").toString());
        }
        linkLocalizations(out, pixel, ox, oy, labels);
        Properties meta = new Properties();
        meta.setProperty("engine", "MorphoLibJ"); meta.setProperty("dimensions", "2; XY projection");
        meta.setProperty("objects", Integer.toString(objects)); meta.setProperty("unassigned_localizations", Long.toString(locCounts[0]));
        meta.setProperty("pixel_size_nm", Double.toString(pixel)); meta.setProperty("origin_x_nm", Double.toString(ox)); meta.setProperty("origin_y_nm", Double.toString(oy));
        meta.setProperty("area_unit", "nm^2"); meta.setProperty("length_unit", "nm");
        meta.setProperty("metrics", String.join(",", metrics));
        meta.setProperty("localization_count_unit", "rows entering morphology; merged or linked rows count once");
        meta.setProperty("localization_table", "quantification-localizations.csv");
        meta.setProperty("localization_object_table", "localization-objects.csv");
        meta.setProperty("object_label_image", "labels.tif");
        meta.setProperty("morpholibj_source", BinaryImages.class.getProtectionDomain().getCodeSource().getLocation().toString());
        meta.setProperty("imagej_version", IJ.getVersion());
        try (OutputStream f = Files.newOutputStream(out.resolve("morphology.properties"))) { meta.store(f, "MorSTORM shared morphology engine"); }
        System.out.println("MorSTORM: " + objects + " objects; " + locCounts[0] + " unassigned localizations");
    }

    static Map<String, String[]> metricCatalog() throws IOException {
        Map<String, String[]> result = new LinkedHashMap<>();
        InputStream resource = MorstormMorphology.class.getResourceAsStream("/morphology-metrics.tsv");
        require(resource != null, "The bridge is missing its measurement catalog. Rebuild the bridge JAR.");
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(resource, StandardCharsets.UTF_8))) {
            reader.readLine();
            String line;
            while ((line = reader.readLine()) != null) {
                String[] fields = line.split("\t", -1);
                require(fields.length == 8, "Invalid measurement catalog");
                result.put(fields[0], fields);
            }
        }
        return result;
    }

    /** Associate complete, ordered quantification records with the calibrated label grid. */
    static void linkLocalizations(Path out, double pixel, double ox, double oy, ImageProcessor labels) throws IOException {
        Path source = out.resolve("quantification-localizations.csv");
        // Older callers provide coordinates only.
        if (!Files.isRegularFile(source)) source = out.resolve("coordinates.csv");
        try (PushbackReader input = new PushbackReader(Files.newBufferedReader(source, StandardCharsets.UTF_8), 1);
             BufferedWriter output = Files.newBufferedWriter(out.resolve("localization-objects.csv"), StandardCharsets.UTF_8);
             BufferedReader assignments = Files.newBufferedReader(out.resolve("assignments.csv"), StandardCharsets.UTF_8)) {
            List<String> header = csvRecord(input);
            require(header != null, "Missing localization table header");
            int xIndex = header.indexOf("x_nm"), yIndex = header.indexOf("y_nm");
            require(xIndex >= 0 && yIndex >= 0, "Localization table needs x_nm and y_nm");
            Set<String> names = new HashSet<>(Arrays.asList("row_id", "ObjectLabel", "label_col", "label_row"));
            for (int i = 0; i < header.size(); i++) {
                String name = header.get(i);
                while (names.contains(name)) name = "source_" + name;
                header.set(i, name); names.add(name);
            }
            List<String> fields = new ArrayList<>(Arrays.asList("row_id", "ObjectLabel", "label_col", "label_row"));
            fields.addAll(header); writeCsv(output, fields);
            assignments.readLine();
            long row = 0;
            List<String> record;
            while ((record = csvRecord(input)) != null) {
                require(record.size() == header.size(), "Malformed localization row");
                double x = Double.parseDouble(record.get(xIndex)), y = Double.parseDouble(record.get(yIndex));
                int col = (int)Math.floor((x - ox) / pixel), rr = (int)Math.floor((y - oy) / pixel);
                int id = col >= 0 && col < labels.getWidth() && rr >= 0 && rr < labels.getHeight()
                    ? (int)labels.getf(col, rr) : 0;
                String expected = (++row) + "," + id;
                require(expected.equals(assignments.readLine()), "Localization table and assignments are inconsistent");
                fields = new ArrayList<>(Arrays.asList(Long.toString(row), Integer.toString(id),
                        Integer.toString(col), Integer.toString(rr)));
                fields.addAll(record); writeCsv(output, fields);
            }
            require(assignments.readLine() == null, "Missing localization records");
        }
    }

    /** Read CSV including quoted commas, quotes, and multiline metadata fields. */
    static List<String> csvRecord(PushbackReader reader) throws IOException {
        List<String> fields = new ArrayList<>();
        StringBuilder field = new StringBuilder();
        boolean quoted = false, consumed = false;
        int value;
        while ((value = reader.read()) != -1) {
            consumed = true;
            char c = (char)value;
            if (c == '"') {
                if (quoted) {
                    int next = reader.read();
                    if (next == '"') field.append('"');
                    else {
                        quoted = false;
                        if (next != -1) reader.unread(next);
                    }
                } else {
                    require(field.length() == 0, "Unexpected CSV quote"); quoted = true;
                }
            } else if (c == ',' && !quoted) {
                fields.add(field.toString()); field.setLength(0);
            } else if ((c == '\n' || c == '\r') && !quoted) {
                if (c == '\r') {
                    int next = reader.read();
                    if (next != '\n' && next != -1) reader.unread(next);
                }
                fields.add(field.toString()); return fields;
            } else field.append(c);
        }
        require(!quoted, "Unclosed CSV quote");
        if (!consumed) return null;
        fields.add(field.toString()); return fields;
    }

    static void writeCsv(Writer output, List<String> fields) throws IOException {
        for (int i = 0; i < fields.size(); i++) {
            if (i > 0) output.write(',');
            output.write('"'); output.write(fields.get(i).replace("\"", "\"\"")); output.write('"');
        }
        output.write('\n');
    }
}
