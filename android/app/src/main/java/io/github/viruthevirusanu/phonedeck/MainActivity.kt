package io.github.viruthevirusanu.phonedeck

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.graphics.drawable.StateListDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.text.TextUtils
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.view.inputmethod.InputMethodManager
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.widget.AppCompatButton
import androidx.appcompat.widget.AppCompatEditText
import androidx.core.content.ContextCompat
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

    /** True while the WebView surface is the active screen (connecting, live, or error). */
    private var webActive = false
    /** Connection summary pushed by the web UI for the native toolbar; presentation only. */
    private var webConnState = "disconnected"
    private var webHostName = ""
    private var shellTheme = "dark"
    private var palette: ShellPalette = PALETTES.getValue("dark")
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

        // targetSdk 35 draws edge-to-edge. Insets are consumed once at the shell root so the
        // WebView never adds a second safe-area inset on top of the native padding.
        WindowCompat.setDecorFitsSystemWindows(window, false)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            window.isNavigationBarContrastEnforced = false
        }

        val prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        shellTheme = normalizeTheme(prefs.getString(KEY_THEME, "dark"))
        palette = paletteFor(shellTheme)

        b = ActivityMainBinding.inflate(layoutInflater)
        setContentView(b.root)
        setSupportActionBar(b.toolbar)
        supportActionBar?.setDisplayShowTitleEnabled(false)
        b.toolbar.title = ""
        b.toolbar.subtitle = ""

        hosts = HostStore(this)
        tokens = TokenStore(this)
        keepAwake = prefs.getBoolean(KEY_KEEP_AWAKE, false)

        applySystemBarInsets()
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

        applyPalette(palette)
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
            setBackgroundColor(palette.bg)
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
            if (webActive) {
                webConnState = "connecting"
                webHostName = ""
                renderToolbarStatus()
            }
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
            setConnectError(getString(R.string.bad_address))
            return
        }
        setConnectError("")
        connect(target, remember = true)
    }

    private fun setConnectError(message: String) {
        b.connectError.text = message
        b.connectError.visibility = if (message.isEmpty()) View.GONE else View.VISIBLE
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
        if (remember) hosts.remember(target.origin)
        hosts.setLast(target.origin)
        webConnState = "connecting"
        webHostName = ""
        showWeb()
        val url = target.url + (pairingCode?.let { "#pair=$it" } ?: "")
        b.webview.loadUrl(url)
    }

    private fun showWeb() {
        hideKeyboard()
        b.connectView.visibility = View.GONE
        b.webContainer.visibility = View.VISIBLE
        webActive = true
        applyKeepAwake()
        invalidateOptionsMenu()
        renderToolbarStatus()
    }

    private fun showConnect() {
        if (fullscreen) applyFullscreen(false)
        hideKeyboard()
        webActive = false
        webConnState = "disconnected"
        webHostName = ""
        applyKeepAwake()
        b.webContainer.visibility = View.GONE
        b.connectView.visibility = View.VISIBLE
        b.errorView.visibility = View.GONE
        b.errorDetail.visibility = View.GONE
        setConnectError("")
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
        renderToolbarStatus()
    }

    private fun hideKeyboard() {
        try {
            val imm = getSystemService(Context.INPUT_METHOD_SERVICE) as? InputMethodManager
            imm?.hideSoftInputFromWindow(b.root.windowToken, 0)
        } catch (_: Exception) {
            // Keyboard was not open.
        }
        b.hostInput.clearFocus()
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
        val p = palette
        b.discoveryStatus.text = getString(R.string.discovered_laptops, laptops.size)
        b.discoveryStatus.visibility = View.VISIBLE
        b.discoveredHosts.visibility = View.VISIBLE
        for (laptop in laptops) {
            val row = AppCompatButton(this).apply {
                text = laptop.displayLabel
                isAllCaps = false
                gravity = Gravity.START or Gravity.CENTER_VERTICAL
                minHeight = dp(56)
                setPadding(dp(14), dp(10), dp(14), dp(10))
                clearButtonTint(this)
                background = buttonBackground(p, p.surface, p.line, 1, 14)
                setTextColor(p.text)
                stateListAnimator = null
                setOnClickListener { connect(laptop.origin, remember = true) }
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(8) }
            }
            b.discoveredHosts.addView(row)
        }
    }

    private fun renderSavedHosts() {
        b.savedHosts.removeAllViews()
        val p = palette
        val recent = hosts.recent()
        b.savedEmpty.visibility = if (recent.isEmpty()) View.VISIBLE else View.GONE

        recent.forEach { host ->
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(4), dp(4), dp(4), dp(4))
                background = roundedDrawable(p.surface, p.line, 1, 14)
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(8) }
            }
            val open = AppCompatButton(this).apply {
                text = host
                isAllCaps = false
                gravity = Gravity.START or Gravity.CENTER_VERTICAL
                minHeight = dp(48)
                minWidth = 0
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                setPadding(dp(12), dp(8), dp(12), dp(8))
                clearButtonTint(this)
                background = flatRipple(p)
                setTextColor(p.text)
                stateListAnimator = null
                layoutParams = LinearLayout.LayoutParams(
                    0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f
                )
                setOnClickListener { connect(host, remember = false) }
            }
            val forget = AppCompatButton(this).apply {
                text = getString(R.string.forget)
                isAllCaps = false
                minHeight = dp(48)
                minWidth = 0
                setPadding(dp(12), dp(8), dp(12), dp(8))
                clearButtonTint(this)
                background = flatRipple(p)
                setTextColor(p.danger)
                stateListAnimator = null
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
                setOnClickListener {
                    hosts.forget(host)
                    normalize(host)?.let { tokens.clear(it.hostKey) }
                    renderSavedHosts()
                }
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
        val target = currentHostKey.ifEmpty { hostKeyOf(b.webview.url) }
        if (target.isNotEmpty()) {
            b.errorDetail.text = getString(R.string.error_detail, target)
            b.errorDetail.visibility = View.VISIBLE
        } else {
            b.errorDetail.text = ""
            b.errorDetail.visibility = View.GONE
        }
        b.errorView.visibility = View.VISIBLE
        b.connectView.visibility = View.GONE
        b.webContainer.visibility = View.VISIBLE
        webActive = true
        webConnState = "error"
        webHostName = ""
        renderToolbarStatus()
        applyKeepAwake()
        invalidateOptionsMenu()
    }

    private fun applyKeepAwake() {
        if (keepAwake && webActive) {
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
            // Normal mode: keep chrome clear of bars, cutouts and the keyboard. Focus mode hides
            // bars itself, so only real display cutouts pad the full-screen deck; transient bars
            // must not resize or shift the matrix.
            val safe = if (fullscreen) {
                insets.getInsets(WindowInsetsCompat.Type.displayCutout())
            } else {
                insets.getInsets(
                    WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
                )
            }
            val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
            view.setPadding(safe.left, safe.top, safe.right, maxOf(safe.bottom, ime.bottom))
            WindowInsetsCompat.CONSUMED
        }
    }

    private fun applyPalette(next: ShellPalette) {
        palette = next
        window.decorView.setBackgroundColor(next.bg)
        b.root.setBackgroundColor(next.bg)
        b.toolbar.setBackgroundColor(next.surface)
        b.toolbar.setPopupTheme(
            if (next.light) R.style.ThemeOverlay_PhoneDeck_Popup_Light
            else R.style.ThemeOverlay_PhoneDeck_Popup_Dark
        )
        b.toolbar.overflowIcon = tintedDrawable(R.drawable.ic_more_vert, next.text)
        ViewCompat.setBackgroundTintList(b.toolbarMark, ColorStateList.valueOf(next.accent))
        b.toolbarMark.imageTintList = ColorStateList.valueOf(next.accentInk)
        b.toolbarTitle.setTextColor(next.text)
        applyPaletteToTree(b.root, next)
        b.webview.setBackgroundColor(next.bg)
        b.progress.progressTintList = ColorStateList.valueOf(next.accent)
        applySystemBarColors(next)
        renderToolbarStatus()
        if (::hosts.isInitialized && b.connectView.visibility == View.VISIBLE) {
            renderSavedHosts()
        }
    }

    private fun applyPaletteToTree(view: View, p: ShellPalette) {
        when (view.tag as? String) {
            TAG_BG -> view.setBackgroundColor(p.bg)
            TAG_CARD -> view.background = roundedDrawable(p.surface, p.line, 1, 16)
            TAG_DIVIDER -> view.setBackgroundColor(p.line)
            TAG_TEXT -> (view as? TextView)?.setTextColor(p.text)
            TAG_MUTED -> (view as? TextView)?.setTextColor(p.muted)
            TAG_DANGER -> (view as? TextView)?.setTextColor(p.danger)
            TAG_ACCENT -> (view as? TextView)?.setTextColor(p.accent)
            TAG_BUTTON -> (view as? Button)?.let { styleButton(it, p, primary = false) }
            TAG_BUTTON_PRIMARY -> (view as? Button)?.let { styleButton(it, p, primary = true) }
            TAG_INPUT -> (view as? EditText)?.let { styleInput(it, p) }
            TAG_MARK -> (view as? ImageView)?.let { mark ->
                ViewCompat.setBackgroundTintList(mark, ColorStateList.valueOf(p.accent))
                mark.imageTintList = ColorStateList.valueOf(p.accentInk)
            }
            TAG_MARK_ALERT -> (view as? ImageView)?.let { mark ->
                ViewCompat.setBackgroundTintList(mark, ColorStateList.valueOf(p.surfaceAlt))
                mark.imageTintList = ColorStateList.valueOf(p.danger)
            }
        }
        if (view is ViewGroup) {
            for (i in 0 until view.childCount) applyPaletteToTree(view.getChildAt(i), p)
        }
    }

    private fun styleButton(button: Button, p: ShellPalette, primary: Boolean) {
        ViewCompat.setBackgroundTintList(button, null)
        button.isAllCaps = false
        button.minHeight = dp(48)
        button.gravity = Gravity.CENTER
        button.setPadding(dp(16), dp(10), dp(16), dp(10))
        button.compoundDrawablePadding = dp(8)
        val fill = if (primary) p.accent else p.surfaceAlt
        val stroke = if (primary) p.accent else p.line
        val ink = if (primary) p.accentInk else p.text
        button.background = buttonBackground(p, fill, stroke, 1, 12)
        button.setTextColor(ink)
        tintCompoundDrawables(button, ink)
        button.stateListAnimator = null
    }

    private fun styleInput(input: EditText, p: ShellPalette) {
        ViewCompat.setBackgroundTintList(input, null)
        input.background = fieldBackground(p)
        input.setTextColor(p.text)
        input.setHintTextColor(p.muted)
        input.setPadding(dp(16), dp(14), dp(16), dp(14))
        input.minHeight = dp(52)
        input.highlightColor = accentAlpha(p.accent, 0x33)
    }

    private fun clearButtonTint(button: AppCompatButton) {
        ViewCompat.setBackgroundTintList(button, null)
    }

    private fun tintCompoundDrawables(button: Button, color: Int) {
        val drawables = button.compoundDrawablesRelative
        for (i in drawables.indices) {
            drawables[i]?.mutate()?.setTint(color)
        }
    }

    private fun tintedDrawable(resId: Int, color: Int): Drawable? =
        ContextCompat.getDrawable(this, resId)?.mutate()?.apply { setTint(color) }

    private fun roundedDrawable(
        fill: Int,
        strokeColor: Int,
        strokeDp: Int,
        radiusDp: Int
    ): GradientDrawable = GradientDrawable().apply {
        shape = GradientDrawable.RECTANGLE
        cornerRadius = dp(radiusDp).toFloat()
        setColor(fill)
        if (strokeDp > 0) setStroke(dp(strokeDp), strokeColor)
    }

    private fun buttonBackground(
        p: ShellPalette,
        fill: Int,
        strokeColor: Int,
        strokeDp: Int,
        radiusDp: Int
    ): Drawable {
        val content = roundedDrawable(fill, strokeColor, strokeDp, radiusDp)
        val mask = roundedDrawable(Color.WHITE, 0, 0, radiusDp)
        return RippleDrawable(ColorStateList.valueOf(accentAlpha(p.accent, 0x33)), content, mask)
    }

    private fun flatRipple(p: ShellPalette): Drawable {
        val content = roundedDrawable(Color.TRANSPARENT, 0, 0, 12)
        val mask = roundedDrawable(Color.WHITE, 0, 0, 12)
        return RippleDrawable(ColorStateList.valueOf(accentAlpha(p.accent, 0x33)), content, mask)
    }

    private fun fieldBackground(p: ShellPalette): Drawable {
        val idle = roundedDrawable(p.surface, p.line, 1, 12)
        val focused = roundedDrawable(p.surface, p.accent, 2, 12)
        return StateListDrawable().apply {
            addState(intArrayOf(android.R.attr.state_focused), focused)
            addState(intArrayOf(), idle)
        }
    }

    private fun accentAlpha(color: Int, alpha: Int): Int =
        (alpha shl 24) or (color and 0x00FFFFFF)

    private fun applySystemBarColors(p: ShellPalette) {
        @Suppress("DEPRECATION")
        window.statusBarColor = p.bg
        @Suppress("DEPRECATION")
        window.navigationBarColor = p.bg
        val controller = WindowCompat.getInsetsController(window, b.root)
        controller.isAppearanceLightStatusBars = p.light
        controller.isAppearanceLightNavigationBars = p.light
    }

    private fun renderToolbarStatus() {
        if (!::b.isInitialized) return
        val p = palette
        val text: String
        val dotColor: Int
        when {
            !webActive -> {
                text = getString(R.string.status_not_connected)
                dotColor = p.muted
            }
            webConnState == "online" -> {
                text = if (webHostName.isNotEmpty()) {
                    getString(R.string.status_connected_to, webHostName)
                } else {
                    getString(R.string.status_connected)
                }
                dotColor = p.ok
            }
            webConnState == "error" -> {
                text = getString(R.string.status_unreachable)
                dotColor = p.danger
            }
            webConnState == "offline" -> {
                text = getString(R.string.status_reconnecting)
                dotColor = p.warn
            }
            else -> {
                text = getString(R.string.status_connecting)
                dotColor = p.warn
            }
        }
        b.toolbarStatus.setTextColor(p.muted)
        b.toolbarStatus.text = text
        val dot = GradientDrawable().apply {
            shape = GradientDrawable.OVAL
            setColor(dotColor)
            setSize(dp(7), dp(7))
            setBounds(0, 0, dp(7), dp(7))
        }
        b.toolbarStatus.setCompoundDrawablesRelativeWithIntrinsicBounds(dot, null, null, null)
        b.toolbarStatus.compoundDrawablePadding = dp(6)
        b.toolbarStatus.contentDescription = text
    }

    private fun cleanHostLabel(raw: String?): String {
        if (raw == null) return ""
        val out = StringBuilder()
        var pendingSpace = false
        for (ch in raw) {
            if (out.length >= 48) break
            if (ch == ' ' || ch == '\n' || ch == '\r' || ch == '\t') {
                if (out.isNotEmpty()) pendingSpace = true
                continue
            }
            if (Character.isISOControl(ch)) continue
            if (pendingSpace) {
                out.append(' ')
                pendingSpace = false
            }
            out.append(ch)
        }
        return out.toString().trim()
    }

    private fun normalizeTheme(raw: String?): String {
        val key = raw?.trim()?.lowercase().orEmpty()
        return when (key) {
            "dark", "light", "aura", "techno" -> key
            "system" -> {
                val night = (resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) ==
                    Configuration.UI_MODE_NIGHT_YES
                if (night) "dark" else "light"
            }
            else -> "dark"
        }
    }

    private fun paletteFor(key: String): ShellPalette =
        PALETTES[key] ?: PALETTES.getValue("dark")

    /** Focus-mode full screen: hide the native toolbar and system bars until the web UI exits. */
    private fun applyFullscreen(enabled: Boolean) {
        val next = enabled && webActive && b.webContainer.visibility == View.VISIBLE
        if (fullscreen == next) {
            if (next) applyWindowChrome()
            return
        }
        fullscreen = next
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
        controller.isAppearanceLightStatusBars = palette.light
        controller.isAppearanceLightNavigationBars = palette.light
        ViewCompat.requestApplyInsets(b.root)
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menuInflater.inflate(R.menu.main, menu)
        return true
    }

    override fun onPrepareOptionsMenu(menu: Menu): Boolean {
        menu.findItem(R.id.action_keep_awake)?.apply {
            isVisible = webActive
            isChecked = keepAwake
        }
        menu.findItem(R.id.action_reload)?.isVisible = webActive
        menu.findItem(R.id.action_change_laptop)?.isVisible = webActive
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
            if (webActive) {
                b.errorView.visibility = View.GONE
                webConnState = "connecting"
                webHostName = ""
                renderToolbarStatus()
                b.webview.reload()
            }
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
        renderToolbarStatus()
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

    /**
     * A newer laptop web UI pushes theme and connection state through the bridge itself. When a
     * phone with this shell connects to an older laptop build, observe the existing DOM contract
     * instead (attributes only, presentation-only bridge calls, no reloads).
     */
    private fun installLegacySyncFallback() {
        b.webview.evaluateJavascript(
            """(function(){
  try {
    var root = document.documentElement;
    if (!root || root.dataset.nativeShell || window.__phoneDeckLegacySync) return;
    window.__phoneDeckLegacySync = true;
    function apply() {
      try {
        var bridge = window.PhoneDeckNative;
        if (!bridge) return;
        var app = document.getElementById('app');
        var chip = document.getElementById('chip');
        var state = (app && app.dataset.conn) || (chip && chip.dataset.state) || '';
        if (state && typeof bridge.setConnection === 'function') {
          var host = '';
          if (state === 'online') {
            var node = document.querySelector('#screen-dashboard .hero-name');
            var label = node ? String(node.textContent || '').trim() : '';
            if (label && label !== 'Your laptop') host = label;
          }
          bridge.setConnection(state, host);
        }
        if (root.dataset.theme && typeof bridge.setTheme === 'function') bridge.setTheme(root.dataset.theme);
      } catch (e) {}
    }
    var observer = new MutationObserver(apply);
    observer.observe(root, { attributes: true, attributeFilter: ['data-theme'] });
    var app = document.getElementById('app');
    var chip = document.getElementById('chip');
    if (app) observer.observe(app, { attributes: true, attributeFilter: ['data-conn'] });
    if (chip) observer.observe(chip, { attributes: true, attributeFilter: ['data-state'] });
    apply();
    setTimeout(apply, 400);
    setTimeout(apply, 1400);
  } catch (e) {}
})();""".trimIndent(),
            null
        )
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

        /** Presentation-only theme sync so native chrome matches the web theme without reloading. */
        @JavascriptInterface
        fun setTheme(theme: String?) {
            val raw = theme?.take(24)
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                val next = normalizeTheme(raw)
                if (next == shellTheme) return@runOnUiThread
                shellTheme = next
                getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                    .putString(KEY_THEME, next).apply()
                applyPalette(paletteFor(next))
            }
        }

        /** Presentation-only connection summary for the native toolbar (no tokens or URLs). */
        @JavascriptInterface
        fun setConnection(state: String?, host: String?) {
            val rawState = state?.trim()?.lowercase()?.take(16).orEmpty()
            val nextState = when (rawState) {
                "online", "connecting", "offline", "disconnected", "error" -> rawState
                else -> "disconnected"
            }
            val nextHost = cleanHostLabel(host)
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                if (!webActive) return@runOnUiThread
                if (webConnState == nextState && webHostName == nextHost) return@runOnUiThread
                webConnState = nextState
                webHostName = nextHost
                renderToolbarStatus()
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
            if (webActive) {
                webConnState = "connecting"
                webHostName = ""
                renderToolbarStatus()
            }
        }

        override fun onPageFinished(view: WebView?, url: String?) {
            super.onPageFinished(view, url)
            b.progress.visibility = View.GONE
            if (url?.startsWith("http://") == true || url?.startsWith("https://") == true) {
                installLegacySyncFallback()
            }
        }

        override fun onReceivedError(
            view: WebView?,
            request: WebResourceRequest?,
            error: WebResourceError?
        ) {
            super.onReceivedError(view, request, error)
            if (request?.isForMainFrame == true) {
                showWebError(getString(R.string.unreachable_body))
            }
        }

        override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
            val uri = request?.url ?: return false
            val targetKey = hostKeyOf(uri.toString())
            if (targetKey.isNotEmpty() && targetKey == currentHostKey) return false
            return openExternal(uri)
        }
    }

    private data class ShellPalette(
        val bg: Int,
        val surface: Int,
        val surfaceAlt: Int,
        val line: Int,
        val text: Int,
        val muted: Int,
        val accent: Int,
        val accentInk: Int,
        val ok: Int,
        val warn: Int,
        val danger: Int,
        val light: Boolean
    )

    private companion object {
        const val BRIDGE = "PhoneDeckNative"
        const val PREFS = "phonedeck"
        const val KEY_KEEP_AWAKE = "keep_screen_on"
        const val KEY_THEME = "shell_theme"

        const val TAG_BG = "shell_bg"
        const val TAG_CARD = "shell_card"
        const val TAG_DIVIDER = "shell_divider"
        const val TAG_TEXT = "shell_text"
        const val TAG_MUTED = "shell_muted"
        const val TAG_DANGER = "shell_danger"
        const val TAG_ACCENT = "shell_accent"
        const val TAG_BUTTON = "shell_button"
        const val TAG_BUTTON_PRIMARY = "shell_button_primary"
        const val TAG_INPUT = "shell_input"
        const val TAG_MARK = "shell_mark"
        const val TAG_MARK_ALERT = "shell_mark_alert"

        val PALETTES: Map<String, ShellPalette> = mapOf(
            "dark" to ShellPalette(
                0xFF0D1117.toInt(), 0xFF151B23.toInt(), 0xFF1C242E.toInt(), 0xFF2A3441.toInt(),
                0xFFE8EDF3.toInt(), 0xFF9AA7B5.toInt(), 0xFF62A8FF.toInt(), 0xFF06121F.toInt(),
                0xFF52C58A.toInt(), 0xFFF0B24A.toInt(), 0xFFFF7A7A.toInt(), light = false
            ),
            "light" to ShellPalette(
                0xFFF3F5F8.toInt(), 0xFFFFFFFF.toInt(), 0xFFEDF0F4.toInt(), 0xFFD9DFE7.toInt(),
                0xFF121A23.toInt(), 0xFF536070.toInt(), 0xFF1560D4.toInt(), 0xFFFFFFFF.toInt(),
                0xFF17794A.toInt(), 0xFF8A5A00.toInt(), 0xFFB42323.toInt(), light = true
            ),
            "aura" to ShellPalette(
                0xFF04060C.toInt(), 0xFF0D1425.toInt(), 0xFF1B2742.toInt(), 0xFF274B62.toInt(),
                0xFFEFF8FF.toInt(), 0xFF9DB2CF.toInt(), 0xFF6EE7FF.toInt(), 0xFF031018.toInt(),
                0xFF5EF2B2.toInt(), 0xFFFFD166.toInt(), 0xFFFF7AB6.toInt(), light = false
            ),
            "techno" to ShellPalette(
                0xFF030608.toInt(), 0xFF071016.toInt(), 0xFF0A1820.toInt(), 0xFF163A45.toInt(),
                0xFFD9FBFF.toInt(), 0xFF6EA5B3.toInt(), 0xFF22D3EE.toInt(), 0xFF001014.toInt(),
                0xFF7CF5B1.toInt(), 0xFFFFD166.toInt(), 0xFFFF5D8F.toInt(), light = false
            )
        )
    }
}
