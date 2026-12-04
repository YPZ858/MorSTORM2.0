import ij.IJ;
import ij.ImageJ;
import java.util.Base64;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;

/** ThunderSTORM needs an ImageJ instance for its results-table window.
 * Create that instance without showing the main window, then run the batch macro.
 * A desktop-capable JVM is required; morphology uses a separate headless JVM.
 */
public final class MorstormThunderstorm {
    public static void main(String[] args) {
        try {
            if (args.length == 3 && "--base64".equals(args[0]))
                args = new String[]{new String(Base64.getDecoder().decode(args[1]),StandardCharsets.UTF_8),
                    new String(Base64.getDecoder().decode(args[2]),StandardCharsets.UTF_8)};
            if (args.length != 2) throw new IllegalArgumentException("macro_path settings_path");
            // Disambiguate the upstream filter/estimator macro key sigma.
            // Unique service names avoid classloader-dependent duplicate ordering.
            Path settingsPath = Paths.get(args[1]);
            List<String> lines = Files.readAllLines(settingsPath, StandardCharsets.UTF_8);
            if (lines.size() >= 4 && lines.get(3).matches("(?s).*(?:^|\\s)filterwidth=.*")) {
                String scoped = lines.get(3)
                    .replace("filter=[Gaussian filter]", "filter=[MorSTORM Gaussian filter]")
                    .replace("filter=[Lowered Gaussian filter]", "filter=[MorSTORM Lowered Gaussian filter]");
                lines.set(3, scoped);
                Path runtimePath = Paths.get(args[1] + ".runtime.txt");
                Files.write(runtimePath, lines, StandardCharsets.UTF_8);
                args[1] = runtimePath.toString();
            }
            new ImageJ(ImageJ.NO_SHOW);
            IJ.setExceptionHandler(error -> {
                error.printStackTrace(System.err);
                System.exit(1);
            });
            IJ.runMacroFile(args[0], args[1]);
            System.exit(0);
        } catch (Throwable e) { e.printStackTrace(System.err); System.exit(1); }
    }
}
