package io.github.viruthevirusanu.phonedeck

import android.net.Uri

internal data class PairingOffer(val target: Target, val code: String)

private val HOST_RE = Regex("^[A-Za-z0-9._:%-]+$")
private val PORT_RE = Regex("^[0-9]{1,5}$")
private val CODE_RE = Regex("^[0-9]{6}$")

/**
 * Parse the QR payload printed by `phonedeck pair`:
 * `phonedeck://pair?v=1&host=<host>&port=<port>&code=<6 digits>`.
 *
 * Only the exact fields and values are accepted, and the resulting target must
 * normalize to the same HTTP host and port so a QR cannot point the WebView at
 * another origin.
 */
internal fun parsePairingQr(raw: String): PairingOffer? {
    val uri = try {
        Uri.parse(raw)
    } catch (_: Exception) {
        return null
    }
    if (uri.scheme?.lowercase() != "phonedeck") return null
    if (uri.authority != "pair") return null
    if (uri.userInfo != null || uri.port != -1) return null
    val path = uri.path
    if (!path.isNullOrEmpty() && path != "/") return null
    if (uri.fragment != null) return null

    val names = uri.queryParameterNames
    if (names != setOf("v", "host", "port", "code")) return null
    for (name in names) {
        val values = uri.getQueryParameters(name)
        if (values == null || values.size != 1) return null
    }
    if (uri.getQueryParameter("v") != "1") return null

    val host = uri.getQueryParameter("host") ?: return null
    if (host.isEmpty() || host.length > 253 || !HOST_RE.matches(host)) return null

    val portText = uri.getQueryParameter("port") ?: return null
    if (!PORT_RE.matches(portText)) return null
    val port = portText.toIntOrNull() ?: return null
    if (port !in 1..65535) return null

    val code = uri.getQueryParameter("code") ?: return null
    if (!CODE_RE.matches(code)) return null

    val authority = if (host.contains(':')) "[$host]" else host
    val target = normalize("http://$authority:$port") ?: return null
    if (target.scheme != "http" || target.port != port) return null
    if (target.host != host.lowercase()) return null
    return PairingOffer(target, code)
}
