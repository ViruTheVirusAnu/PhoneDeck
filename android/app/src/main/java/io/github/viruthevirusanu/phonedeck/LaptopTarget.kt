package io.github.viruthevirusanu.phonedeck

import android.net.Uri

internal const val DEFAULT_PORT = 8765

internal data class Target(val scheme: String, val host: String, val port: Int) {
    private val defaultPort: Boolean
        get() = (scheme == "https" && port == 443) || (scheme == "http" && port == 80)

    /** Stable per-laptop key for token storage; Uri.host drops the brackets of an IPv6 literal. */
    val hostKey: String
        get() = if (defaultPort) host else "$host:$port"

    /** Authority for URLs, where an IPv6 literal must stay bracketed. */
    private val authority: String
        get() = if (host.contains(':')) "[$host]" else host

    val origin: String
        get() = if (defaultPort) "$scheme://$authority" else "$scheme://$authority:$port"

    val url: String
        get() = "$origin/"
}

internal fun normalize(raw: String): Target? {
    var text = raw.trim()
    if (text.isEmpty()) return null
    val lower = text.lowercase()
    if (lower.contains("://") && !lower.startsWith("http://") && !lower.startsWith("https://")) return null
    if (!lower.startsWith("http://") && !lower.startsWith("https://")) text = "http://$text"

    val uri = try {
        Uri.parse(text)
    } catch (_: Exception) {
        return null
    }
    val scheme = uri.scheme?.lowercase() ?: return null
    if (scheme != "http" && scheme != "https") return null
    val host = uri.host?.trim()?.lowercase() ?: return null
    if (host.isEmpty()) return null
    val port = when {
        uri.port != -1 -> uri.port
        scheme == "https" -> 443
        else -> DEFAULT_PORT
    }
    if (port !in 1..65535) return null
    return Target(scheme, host, port)
}

internal fun hostKeyOf(url: String?): String {
    val uri = try {
        Uri.parse(url ?: return "")
    } catch (_: Exception) {
        return ""
    }
    val host = uri.host ?: return ""
    val scheme = uri.scheme?.lowercase()
    val port = when {
        uri.port != -1 -> uri.port
        scheme == "https" -> 443
        else -> 80
    }
    return if ((scheme == "https" && port == 443) || (scheme == "http" && port == 80)) {
        host
    } else {
        "$host:$port"
    }
}
