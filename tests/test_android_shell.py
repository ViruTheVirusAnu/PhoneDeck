"""Guardrails for the Android companion shell (no Android SDK needed to run these)."""

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ANDROID = REPO_ROOT / "android"
APP = ANDROID / "app" / "src" / "main"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "android.yml"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


def ordered_ids(path):
    tree = ET.parse(path)
    return [el.attrib[ANDROID_NS + "id"] for el in tree.iter() if ANDROID_NS + "id" in el.attrib]


class AndroidShellTests(unittest.TestCase):
    def setUp(self):
        self.gradle = (ANDROID / "app" / "build.gradle.kts").read_text(encoding="utf-8")
        self.manifest = (APP / "AndroidManifest.xml").read_text(encoding="utf-8")
        self.conn_js = (REPO_ROOT / "phonedeck" / "web" / "js" / "conn.js").read_text(encoding="utf-8")
        self.activity = (
            APP / "java" / "io" / "github" / "viruthevirusanu" / "phonedeck" / "MainActivity.kt"
        ).read_text(encoding="utf-8")
        self.menu = (APP / "res" / "menu" / "main.xml").read_text(encoding="utf-8")
        self.strings = (APP / "res" / "values" / "strings.xml").read_text(encoding="utf-8")
        self.token_store = (
            APP / "java" / "io" / "github" / "viruthevirusanu" / "phonedeck" / "TokenStore.kt"
        ).read_text(encoding="utf-8")

    def test_wide_connect_layout_matches_compact_ids_and_centers_form(self):
        base = APP / "res" / "layout" / "activity_main.xml"
        wide = APP / "res" / "layout-w600dp" / "activity_main.xml"
        self.assertTrue(wide.exists(), "layout-w600dp/activity_main.xml missing")
        ns = "{http://schemas.android.com/apk/res/android}"

        def ids_in_order(path):
            tree = ET.parse(path)
            return [el.attrib[ns + "id"] for el in tree.iter() if ns + "id" in el.attrib]

        base_ids = ids_in_order(base)
        wide_ids = ids_in_order(wide)
        self.assertEqual(base_ids, wide_ids)
        self.assertIn("@+id/webview", wide_ids)
        wide_text = wide.read_text(encoding="utf-8")
        self.assertIn('android:id="@+id/web_container"', wide_text)
        self.assertIn('android:id="@+id/webview"', wide_text)
        self.assertIn('android:layout_width="520dp"', wide_text)
        self.assertIn('android:layout_gravity="center_horizontal"', wide_text)
        self.assertIn('android:padding="24dp"', wide_text)
        self.assertIn('android:windowSoftInputMode="adjustResize"', self.manifest)
        self.assertIn('android:configChanges="orientation|screenSize|keyboardHidden|uiMode"', self.manifest)

    def test_package_id_is_consistent(self):
        self.assertIn('namespace = "io.github.viruthevirusanu.phonedeck"', self.gradle)
        self.assertIn('applicationId = "io.github.viruthevirusanu.phonedeck"', self.gradle)
        self.assertIn('android:name=".MainActivity"', self.manifest)

    def test_lan_only_app_declares_internet_and_cleartext(self):
        self.assertIn('android.permission.INTERNET', self.manifest)
        self.assertIn('android:usesCleartextTraffic="true"', self.manifest)
        self.assertIn('android:networkSecurityConfig="@xml/network_security_config"', self.manifest)

    def test_camera_permission_is_optional_feature_and_scanner_is_private(self):
        self.assertIn('android.permission.CAMERA', self.manifest)
        self.assertIn('android.hardware.camera', self.manifest)
        self.assertIn('android:required="false"', self.manifest)
        self.assertIn('android:name=".QrScanActivity"', self.manifest)
        self.assertIn('android:exported="false"', self.manifest)
        for perm in ('ACCESS_FINE_LOCATION', 'ACCESS_COARSE_LOCATION', 'RECORD_AUDIO',
                     'READ_EXTERNAL_STORAGE', 'WRITE_EXTERNAL_STORAGE'):
            self.assertNotIn(perm, self.manifest)

    def test_gradle_adds_only_approved_camera_and_zxing_libraries(self):
        for dep in ("androidx.camera:camera-core:1.4.1", "androidx.camera:camera-camera2:1.4.1",
                    "androidx.camera:camera-lifecycle:1.4.1", "androidx.camera:camera-view:1.4.1",
                    "com.google.zxing:core:3.5.3"):
            self.assertIn(dep, self.gradle)
        self.assertNotIn("play-services", self.gradle)
        self.assertNotIn("mlkit", self.gradle)

    def test_qr_scanner_requests_permission_decodes_qr_and_cleans_up(self):
        scan = (APP / "java" / "io" / "github" / "viruthevirusanu" / "phonedeck" / "QrScanActivity.kt").read_text(encoding="utf-8")
        for token in ("registerForActivityResult", "Manifest.permission.CAMERA", "PreviewView",
                      "ProcessCameraProvider", "ImageAnalysis", "MultiFormatReader",
                      "BarcodeFormat.QR_CODE", "HybridBinarizer", "PlanarYUVLuminanceSource",
                      "EXTRA_PAYLOAD", "unbindAll", "shutdown", "releaseCamera()",
                      "proxy.planes", "proxy.width", "proxy.height", "finish()"):
            self.assertIn(token, scan)
        self.assertNotIn("FileOutputStream", scan)
        self.assertNotIn("ExperimentalGetImage", scan)
        self.assertNotIn("proxy.image", scan)
        self.assertNotIn("http", scan.lower())
        self.assertIn("scan_permission_denied", self.strings)
        self.assertIn("scan_cancel", self.strings)
        self.assertIn("scan_instruction", self.strings)

    def test_pairing_qr_parser_is_strict_and_stays_on_laptop_origin(self):
        kt = (APP / "java" / "io" / "github" / "viruthevirusanu" / "phonedeck" / "PairingQr.kt").read_text(encoding="utf-8")
        for token in ('"phonedeck"', '"pair"', "v", "Regex", "port", "code", "normalize"):
            self.assertIn(token, kt)
        self.assertIn("parsePairingQr", self.activity)
        self.assertIn("#pair=$", self.activity)
        self.assertIn("AlertDialog", self.activity)
        self.assertIn("pair_with_laptop_title", self.activity)

    def test_connect_screen_has_scan_and_discovery_controls_in_both_layouts(self):
        base_ids = ordered_ids(APP / "res" / "layout" / "activity_main.xml")
        wide_ids = ordered_ids(APP / "res" / "layout-w600dp" / "activity_main.xml")
        self.assertEqual(base_ids, wide_ids)
        for new_id in ("@+id/scan_qr_button", "@+id/discover_button",
                       "@+id/discovery_status", "@+id/discovered_hosts"):
            self.assertIn(new_id, base_ids)
        for string in ("scan_qr", "find_laptops", "searching_laptops", "no_laptops_found",
                       "discovered_laptops", "invalid_qr_title", "pair_with_laptop_message"):
            self.assertIn(f'name="{string}"', self.strings)
        self.assertIn('android:accessibilityLiveRegion="polite"', (APP / "res" / "layout" / "activity_main.xml").read_text(encoding="utf-8"))

    def test_android_discovery_uses_udp_broadcast_with_timeout_and_no_extra_permissions(self):
        disc = (APP / "java" / "io" / "github" / "viruthevirusanu" / "phonedeck" / "LanDiscovery.kt").read_text(encoding="utf-8")
        for token in ("DatagramSocket", "broadcast = true", "255.255.255.255", "8766",
                      "JSONObject", "1500", "soTimeout", "use {",
                      'cleaned.ifEmpty { "PhoneDeck" }', "32..126"):
            self.assertIn(token, disc)
        self.assertIn("LanDiscovery", self.activity)
        self.assertIn("discoverButton", self.activity)
        self.assertIn("setOnClickListener", self.activity)
        self.assertIn("DiscoveredLaptop", self.activity)
        # Discovery addresses are only connected after the user taps a result row.
        self.assertIn("renderDiscoveredHosts", self.activity)
        self.assertIn("remember = true", self.activity)

    def test_tokens_use_android_keystore(self):
        self.assertIn('"AndroidKeyStore"', self.token_store)
        self.assertIn('"AES/GCM/NoPadding"', self.token_store)
        self.assertIn("KeyGenParameterSpec", self.token_store)

    def test_web_ui_uses_native_token_store_when_present(self):
        self.assertIn("window.PhoneDeckNative", self.conn_js)
        self.assertIn("NATIVE.getToken()", self.conn_js)
        self.assertIn("NATIVE.setToken", self.conn_js)
        self.assertIn("localStorage.getItem(TOKEN_KEY)", self.conn_js)  # browser fallback

    def test_bridge_name_matches_between_kotlin_and_javascript(self):
        kotlin_name = re.search(r'const val BRIDGE = "([^"]+)"', self.activity)
        self.assertIsNotNone(kotlin_name)
        self.assertEqual(kotlin_name.group(1), "PhoneDeckNative")
        self.assertIn("window.PhoneDeckNative", self.conn_js)

    def test_bridge_methods_match_javascript(self):
        for name in ("getToken", "setToken", "clearToken"):
            self.assertIn(f"fun {name}(", self.activity)
        self.assertIn("NATIVE.getToken()", self.conn_js)
        self.assertIn("NATIVE.setToken", self.conn_js)
        self.assertIn("NATIVE.clearToken()", self.conn_js)

    def test_haptics_have_permission_and_a_native_bridge(self):
        self.assertIn("android.permission.VIBRATE", self.manifest)
        self.assertIn("fun haptic(", self.activity)
        self.assertIn("performHapticFeedback", self.activity)
        self.assertIn("HapticFeedbackConstants", self.activity)

        core_js = (REPO_ROOT / "phonedeck" / "web" / "js" / "core.js").read_text(encoding="utf-8")
        self.assertIn("window.PhoneDeckNative", core_js)
        self.assertIn("bridge.haptic(kind)", core_js)

    def test_r8_keeps_the_javascript_bridge(self):
        proguard = (ANDROID / "app" / "proguard-rules.pro").read_text(encoding="utf-8")
        self.assertIn("isMinifyEnabled = true", self.gradle)
        self.assertIn("@android.webkit.JavascriptInterface", proguard)
        self.assertIn("NativeBridge", proguard)

    def test_committed_gradle_wrapper_pins_gradle(self):
        properties = (ANDROID / "gradle" / "wrapper" / "gradle-wrapper.properties").read_text(encoding="utf-8")
        self.assertIn("gradle-8.9-bin.zip", properties)
        self.assertTrue((ANDROID / "gradlew").exists())
        self.assertTrue((ANDROID / "gradle" / "wrapper" / "gradle-wrapper.jar").exists())

    def test_keep_screen_on_is_a_persisted_connected_only_option(self):
        self.assertIn('android:id="@+id/action_keep_awake"', self.menu)
        self.assertIn('android:checkable="true"', self.menu)
        self.assertIn('@string/keep_screen_on', self.menu)
        self.assertIn("keep_screen_on", self.strings)
        self.assertIn("FLAG_KEEP_SCREEN_ON", self.activity)
        self.assertIn("applyKeepAwake()", self.activity)
        self.assertIn("KEY_KEEP_AWAKE", self.activity)
        self.assertIn("override fun onPause()", self.activity)
        self.assertIn("window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)", self.activity)
        self.assertNotIn("WAKE_LOCK", self.manifest)

    def test_focus_fullscreen_hides_native_chrome_through_a_ui_only_bridge(self):
        deck_js = (REPO_ROOT / "phonedeck" / "web" / "js" / "deck.js").read_text(encoding="utf-8")
        for token in (
            "import androidx.core.view.WindowInsetsControllerCompat",
            "private var fullscreen = false",
            "@JavascriptInterface\n        fun setFullscreen(enabled: Boolean)",
            "WindowCompat.getInsetsController(window, b.root)",
            "controller.hide(WindowInsetsCompat.Type.systemBars())",
            "controller.show(WindowInsetsCompat.Type.systemBars())",
            "WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE",
            "WindowInsetsControllerCompat.BEHAVIOR_DEFAULT",
            "b.toolbar.visibility = View.GONE",
            "b.toolbar.visibility = View.VISIBLE",
            "window.dispatchEvent(new Event('phonedeck:exit-focus'))",
            "if (fullscreen) applyWindowChrome()",
        ):
            self.assertIn(token, self.activity)
        self.assertIn('bridge.setFullscreen(Boolean(on))', deck_js)
        # Fullscreen is a shell UI toggle: it must not gain token, host, or file access.
        bridge = self.activity.split("private inner class NativeBridge", 1)[1].split(
            "private inner class PhoneDeckClient", 1)[0]
        set_fullscreen = bridge.split("fun setFullscreen", 1)[1].split("@JavascriptInterface", 1)[0]
        self.assertNotIn("tokens.", set_fullscreen)
        self.assertNotIn("hosts.", set_fullscreen)
        self.assertNotIn("File", set_fullscreen)
        self.assertNotIn("webview.loadUrl", set_fullscreen)

    def test_ci_builds_debug_and_publishes_signed_releases(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("assembleDebug", workflow)
        self.assertIn("assembleRelease", workflow)
        self.assertIn("PHONEDECK_KEYSTORE_BASE64", workflow)
        self.assertIn("softprops/action-gh-release", workflow)
        self.assertIn("SHA256SUMS", workflow)
        self.assertIn('tags: ["android-v*"]', workflow)
        self.assertIn("refs/tags/android-v", workflow)
        self.assertIn("versionName", workflow)
        self.assertIn("./gradlew --no-daemon assembleDebug", workflow)


if __name__ == "__main__":
    unittest.main()
