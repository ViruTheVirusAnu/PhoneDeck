# The web UI calls these through addJavascriptInterface(); R8 must not rename or remove them.
-keepattributes *Annotation*
-keepclassmembers class io.github.viruthevirusanu.phonedeck.MainActivity$NativeBridge {
    @android.webkit.JavascriptInterface <methods>;
}
