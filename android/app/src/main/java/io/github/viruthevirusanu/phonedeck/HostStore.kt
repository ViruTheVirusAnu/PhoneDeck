package io.github.viruthevirusanu.phonedeck

import android.content.Context

/** Recent laptops, newest first. Only the address is stored here; tokens live in TokenStore. */
class HostStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun recent(): List<String> =
        prefs.getString(KEY_HOSTS, "")
            .orEmpty()
            .split('\n')
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .take(MAX_HOSTS)

    fun remember(host: String) {
        val next = (listOf(host) + recent().filter { it != host }).take(MAX_HOSTS)
        prefs.edit().putString(KEY_HOSTS, next.joinToString("\n")).apply()
    }

    fun forget(host: String) {
        prefs.edit().putString(KEY_HOSTS, recent().filter { it != host }.joinToString("\n")).apply()
        if (lastHost() == host) prefs.edit().remove(KEY_LAST).apply()
    }

    fun lastHost(): String? = prefs.getString(KEY_LAST, null)?.takeIf { it.isNotBlank() }

    fun setLast(host: String) {
        prefs.edit().putString(KEY_LAST, host).apply()
    }

    private companion object {
        const val PREFS = "phonedeck_hosts"
        const val KEY_HOSTS = "hosts"
        const val KEY_LAST = "last"
        const val MAX_HOSTS = 8
    }
}
