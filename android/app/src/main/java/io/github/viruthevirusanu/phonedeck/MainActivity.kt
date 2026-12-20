package io.github.viruthevirusanu.phonedeck

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.HapticFeedbackConstants
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.LinearLayout
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import io.github.viruthevirusanu.phonedeck.databinding.ActivityMainBinding

/**
 * Thin Android shell around the existing PhoneDeck web UI.
 *
 * The shell owns laptop discovery (manual address for now), saved addresses, and encrypted
 * pairing tokens. Everything else is the same HTML/CSS/JS the browser uses, so the laptop
 * remains the single source of truth and the app never needs a cloud service.
 */
class MainActivity : AppCompatActivity() {
    private lateinit var b: ActivityMainBinding
    private lateinit var hosts: HostStore
    private lateinit var tokens: TokenStore

    @Volatile
    private var currentHostKey = ""

    private var connected = false
    private var keepAwake = false
    private var fullscreen = false
    private var discoveryGeneration = 0
    private var discoveryRunning = false

    private val qrScanLauncher =
        registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
            if (result.resultCode != RESULT_OK) return@registerForActivityResult
            val payload = result.data?.getStringExtra(QrScanActivity.EXTRA_PAYLOAD)
                ?: return@registerForActivityResult
            val offer = parsePairingQr(payload)
            if (offer == null) {
                AlertDialog.Builder(this)
                    .setTitle(R.string.invalid_qr_title)
                    .setMessage(R.string.invalid_qr_message)
                    .setPositiveButton(R.string.ok, null)
                    .show()
            } else {
                AlertDialog.Builder(this)
                    .setTitle(R.string.pair_with_laptop_title)
                    .setMessage(getString(R.string.pair_with_laptop_message, offer.target.hostKey))
                    .setPositiveButton(R.string.pair_continue) { _, _ ->
                        connect(offer.target, remember = true, pairingCode = offer.code)
                    }
                    .setNegativeButton(R.string.cancel, null)
                    .show()
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        b = ActivityMainBinding.inflate(layoutInflater)
        setContentView(b.root)
        setSupportActionBar(b.toolbar)

        // targetSdk 35 draws edge-to-edge. Keep the toolbar below the status bar/cutout and the
        // WebView above the navigation bar and keyboard instead of letting them overlap.
        WindowCompat.setDecorFitsSystemWindows(window, false)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            window.isNavigationBarContrastEnforced = false
        }
        applySystemBarInsets()

        hosts = HostStore(this)
        tokens = TokenStore(this)
        keepAwake = getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .getBoolean(KEY_KEEP_AWAKE, false)

        setupWebView()
        setupConnectScreen()

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (fullscreen) {
                    applyFullscreen(false)
                    b.webview.evaluateJavascript(
                        "window.dispatchEvent(new Event('phonedeck:exit-focus'))", null
                    )
                    return
                }
                if (b.webContainer.visibility != View.VISIBLE) {
                    finish()
                    return
                }
                if (b.webview.canGoBack()) b.webview.goBack() else showConnect()
            }
        })

        hosts.lastHost()?.let { connect(it, remember = false) } ?: showConnect()
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView() {
        b.webview.apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.javaScriptCanOpenWindowsAutomatically = false
            settings.setGeolocationEnabled(false)
            settings.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            settings.setSupportZoom(false)
            settings.builtInZoomControls = false
            settings.displayZoomControls = false
            settings.userAgentString =
                (settings.userAgentString ?: "PhoneDeck") + " PhoneDeckAndroid/" + BuildConfig.VERSION_NAME

            addJavascriptInterface(NativeBridge(), BRIDGE)
            webViewClient = PhoneDeckClient()
            webChromeClient = object : WebChromeClient() {
                override fun onProgressChanged(view: WebView?, newProgress: Int) {
                    b.progress.progress = newProgress
                    b.progress.visibility = if (newProgress in 1..99) View.VISIBLE else View.GONE
                }
            }
            setBackgroundColor(Color.parseColor("#0D1117"))
        }
    }

    private fun setupConnectScreen() {
        b.connectButton.setOnClickListener { submitAddress(b.hostInput.text.toString()) }
        b.hostInput.setOnEditorActionListener { _, _, _ ->
            submitAddress(b.hostInput.text.toString())
            true
        }
        b.retryButton.setOnClickListener {
            b.errorView.visibility = View.GONE
            b.webview.reload()
        }
        b.changeLaptopButton.setOnClickListener { showConnect() }
        b.scanQrButton.setOnClickListener {
            qrScanLauncher.launch(Intent(this, QrScanActivity::class.java))
        }
        b.discoverButton.setOnClickListener { startDiscovery() }
        renderSavedHosts()
    }

    private fun submitAddress(raw: String) {
        val target = normalize(raw)
        if (target == null) {
            b.connectError.text = getString(R.string.bad_address)
            return
        }
        b.connectError.text = ""
        connect(target, remember = true)
    }

    private fun connect(raw: String, remember: Boolean) {
        val target = normalize(raw)
        if (target == null) {
            showConnect()
            return
        }
        connect(target, remember)
    }

    private fun connect(target: Target, remember: Boolean, pairingCode: String? = null) {
        currentHostKey = target.hostKey
        connected = true
        if (remember) hosts.remember(target.origin)
        hosts.setLast(target.origin)
        showWeb()
        b.toolbar.title = target.hostKey
        b.toolbar.subtitle = getString(R.string.app_name)
        b.webview.loadUrl(target.url + (pairingCode?.let { "#pair=$it" } ?: ""))
    }

    private fun showWeb() {
        b.connectView.visibility = View.GONE
        b.webContainer.visibility = View.VISIBLE
        connected = true
        applyKeepAwake()
        invalidateOptionsMenu()
    }

    private fun showConnect() {
        if (fullscreen) applyFullscreen(false)
        connected = false
        applyKeepAwake()
        b.webContainer.visibility = View.GONE
        b.connectView.visibility = View.VISIBLE
        b.toolbar.title = getString(R.string.app_name)
        b.toolbar.subtitle = getString(R.string.android_app)
        b.connectError.text = ""
        b.discoveredHosts.removeAllViews()
        b.discoveredHosts.visibility = View.GONE
        b.discoveryStatus.text = ""
        b.discoveryStatus.visibility = View.GONE
        b.discoverButton.isEnabled = true
        discoveryRunning = false
        discoveryGeneration++
        if (b.hostInput.text.isNullOrBlank()) {
            hosts.lastHost()?.let { b.hostInput.setText(it) }
        }
        renderSavedHosts()
        b.hostInput.requestFocus()
        invalidateOptionsMenu()
    }

    private fun startDiscovery() {
        if (discoveryRunning) return
        discoveryRunning = true
        val generation = ++discoveryGeneration
        b.discoverButton.isEnabled = false
        b.discoveryStatus.visibility = View.VISIBLE
        b.discoveryStatus.text = getString(R.string.searching_laptops)
        b.discoveredHosts.removeAllViews()
        b.discoveredHosts.visibility = View.GONE

        Thread {
            val found = LanDiscovery().discover()
            runOnUiThread {
                if (generation != discoveryGeneration || isFinishing || isDestroyed) {
                    return@runOnUiThread
                }
                discoveryRunning = false
                b.discoverButton.isEnabled = true
                renderDiscoveredHosts(found)
            }
        }.start()
    }

    private fun renderDiscoveredHosts(laptops: List<DiscoveredLaptop>) {
        b.discoveredHosts.removeAllViews()
        if (laptops.isEmpty()) {
            b.discoveryStatus.text = getString(R.string.no_laptops_found)
            b.discoveryStatus.visibility = View.VISIBLE
            b.discoveredHosts.visibility = View.GONE
            return
        }
        b.discoveryStatus.text = getString(R.string.discovered_laptops, laptops.size)
        b.discoveryStatus.visibility = View.VISIBLE
        b.discoveredHosts.visibility = View.VISIBLE
        for (laptop in laptops) {
            val row = Button(this).apply {
                text = laptop.displayLabel
                isAllCaps = false
                setOnClickListener { connect(laptop.origin, remember = true) }
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
            }
            b.discoveredHosts.addView(row)
        }
    }

    private fun renderSavedHosts() {
        b.savedHosts.removeAllViews()
        val recent = hosts.recent()
        b.savedEmpty.visibility = if (recent.isEmpty()) View.VISIBLE else View.GONE

        recent.forEach { host ->
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                setPadding(0, dp(4), 0, dp(4))
            }
            val open = Button(this).apply {
                text = host
                isAllCaps = false
                setOnClickListener { connect(host, remember = false) }
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            }
            val forget = Button(this).apply {
                text = getString(R.string.forget)
                isAllCaps = false
                setOnClickListener {
                    hosts.forget(host)
                    normalize(host)?.let { tokens.clear(it.hostKey) }
                    renderSavedHosts()
                }
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
            }
            row.addView(open)
            row.addView(forget)
            b.savedHosts.addView(row)
        }
    }

    private fun showWebError(message: String) {
        if (fullscreen) applyFullscreen(false)
        b.progress.visibility = View.GONE
        b.errorText.text = message
        b.errorView.visibility = View.VISIBLE
        b.connectView.visibility = View.GONE
        b.webContainer.visibility = View.VISIBLE
        connected = true
        applyKeepAwake()
        invalidateOptionsMenu()
    }

    private fun applyKeepAwake() {
        if (keepAwake && connected) {
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        } else {
            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
    }

    private fun openExternal(uri: Uri): Boolean {
        val scheme = uri.scheme?.lowercase()
        if (scheme != "http" && scheme != "https" && scheme != "mailto") return true
        return try {
            startActivity(Intent(Intent.ACTION_VIEW, uri))
            true
        } catch (_: Exception) {
            true
        }
    }

    private fun applySystemBarInsets() {
        ViewCompat.setOnApplyWindowInsetsListener(b.root) { view, insets ->
            val bars = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
            )
            val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
            view.setPadding(bars.left, bars.top, bars.right, maxOf(bars.bottom, ime.bottom))
            insets
        }
    }

    /** Focus-mode full screen: hide the native toolbar and system bars until the web UI exits. */
    private fun applyFullscreen(enabled: Boolean) {
        fullscreen = enabled && connected && b.webContainer.visibility == View.VISIBLE
        applyWindowChrome()
    }

    private fun applyWindowChrome() {
        val controller = WindowCompat.getInsetsController(window, b.root)
        if (fullscreen) {
            b.toolbar.visibility = View.GONE
            controller.systemBarsBehavior =
                WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            controller.hide(WindowInsetsCompat.Type.systemBars())
        } else {
            controller.show(WindowInsetsCompat.Type.systemBars())
            controller.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_DEFAULT
            b.toolbar.visibility = View.VISIBLE
        }
        ViewCompat.requestApplyInsets(b.root)
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menuInflater.inflate(R.menu.main, menu)
        return true
    }

    override fun onPrepareOptionsMenu(menu: Menu): Boolean {
        menu.findItem(R.id.action_keep_awake)?.apply {
            isVisible = connected
            isChecked = keepAwake
        }
        menu.findItem(R.id.action_reload)?.isVisible = connected
        menu.findItem(R.id.action_change_laptop)?.isVisible = connected
        return super.onPrepareOptionsMenu(menu)
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean = when (item.itemId) {
        R.id.action_keep_awake -> {
            keepAwake = !keepAwake
            item.isChecked = keepAwake
            getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putBoolean(KEY_KEEP_AWAKE, keepAwake).apply()
            applyKeepAwake()
            true
        }
        R.id.action_reload -> {
            if (connected) b.webview.reload()
            true
        }
        R.id.action_change_laptop -> {
            showConnect()
            true
        }
        R.id.action_about -> {
            showAbout()
            true
        }
        else -> super.onOptionsItemSelected(item)
    }

    private fun showAbout() {
        AlertDialog.Builder(this)
            .setTitle(R.string.about_title)
            .setMessage(getString(R.string.about_body, BuildConfig.VERSION_NAME))
            .setPositiveButton(R.string.ok, null)
            .show()
    }

    override fun onPause() {
        // The setting is remembered, but a background app must never keep the screen awake.
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        super.onPause()
    }

    override fun onResume() {
        super.onResume()
        applyKeepAwake()
        if (fullscreen) applyWindowChrome()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus && fullscreen) applyWindowChrome()
    }

    override fun onDestroy() {
        discoveryGeneration++
        discoveryRunning = false
        b.webview.destroy()
        super.onDestroy()
    }

    /** Exposed to the web UI as window.PhoneDeckNative. Only the current origin's token is reachable. */
    private inner class NativeBridge {
        @JavascriptInterface
        fun getToken(): String =
            if (currentHostKey.isEmpty()) "" else tokens.get(currentHostKey).orEmpty()

        @JavascriptInterface
        fun setToken(value: String) {
            if (currentHostKey.isNotEmpty() && value.isNotEmpty()) tokens.set(currentHostKey, value)
        }

        @JavascriptInterface
        fun clearToken() {
            if (currentHostKey.isNotEmpty()) tokens.clear(currentHostKey)
        }

        /** Toggle shell-level full screen for the Deck focus mode (UI only, no privileged data). */
        @JavascriptInterface
        fun setFullscreen(enabled: Boolean) {
            runOnUiThread {
                if (!isFinishing && !isDestroyed) applyFullscreen(enabled)
            }
        }

        /** Native haptics keep touch feedback working even when WebView vibration is disabled. */
        @JavascriptInterface
        fun haptic(kind: String) {
            b.webview.post {
                val feedback = when (kind) {
                    "success", "aura", "test" ->
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) HapticFeedbackConstants.CONFIRM
                        else HapticFeedbackConstants.LONG_PRESS
                    "error" ->
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) HapticFeedbackConstants.REJECT
                        else HapticFeedbackConstants.LONG_PRESS
                    else -> HapticFeedbackConstants.VIRTUAL_KEY
                }
                b.webview.performHapticFeedback(feedback)
                if (kind == "aura" || kind == "test") {
                    // Aura gets a small second pulse, matching its web vibration pattern.
                    b.webview.postDelayed({ b.webview.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY) }, 80)
                }
            }
        }
    }

    private inner class PhoneDeckClient : WebViewClient() {
        override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
            super.onPageStarted(view, url, favicon)
            if (fullscreen) applyFullscreen(false)
            currentHostKey = hostKeyOf(url)
            b.errorView.visibility = View.GONE
        }

        override fun onPageFinished(view: WebView?, url: String?) {
            super.onPageFinished(view, url)
            b.progress.visibility = View.GONE
        }

        override fun onReceivedError(
            view: WebView?,
            request: WebResourceRequest?,
            error: WebResourceError?
        ) {
            super.onReceivedError(view, request, error)
            if (request?.isForMainFrame == true) {
                showWebError(
                    getString(R.string.unreachable_title) + "\n\n" + getString(R.string.unreachable_body)
                )
            }
        }

        override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
            val uri = request?.url ?: return false
            val targetKey = hostKeyOf(uri.toString())
            if (targetKey.isNotEmpty() && targetKey == currentHostKey) return false
            return openExternal(uri)
        }
    }

    private companion object {
        const val BRIDGE = "PhoneDeckNative"
        const val PREFS = "phonedeck"
        const val KEY_KEEP_AWAKE = "keep_screen_on"
    }
}
