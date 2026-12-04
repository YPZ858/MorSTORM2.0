import ij.Macro;
import cz.cuni.lf1.lge.ThunderSTORM.filters.ui.GaussianFilterUI;
import cz.cuni.lf1.lge.ThunderSTORM.filters.ui.LoweredGaussianFilterUI;

/** Scope only the duplicate macro sigma key. All filtering uses native code. */
public final class MorstormFilterUI {
    private static String scoped(String options) {
        String width = Macro.getValue(options, "filterwidth", "");
        return width.isEmpty() ? options : "sigma=" + width + " " + options;
    }

    public static final class Gaussian extends GaussianFilterUI {
        @Override public String getName() { return "MorSTORM Gaussian filter"; }
        @Override public void readMacroOptions(String options) {
            String previous = Macro.getOptions();
            try {
                Macro.setOptions(scoped(options));
                super.readMacroOptions(scoped(options));
            } finally { Macro.setOptions(previous); }
        }
    }

    public static final class Lowered extends LoweredGaussianFilterUI {
        @Override public String getName() { return "MorSTORM Lowered Gaussian filter"; }
        @Override public void readMacroOptions(String options) {
            String previous = Macro.getOptions();
            try {
                Macro.setOptions(scoped(options));
                super.readMacroOptions(scoped(options));
            } finally { Macro.setOptions(previous); }
        }
    }
}
