package io.github.viruthevirusanu.phonedeck

import android.annotation.SuppressLint
import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Per-laptop pairing tokens, encrypted with a key that never leaves the Android Keystore.
 *
 * The web UI normally keeps its token in localStorage. Inside the app the PhoneDeckNative
 * bridge forwards it here instead, so a token is not readable as plain text from app data.
 */
class TokenStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun get(host: String): String? {
        val packed = prefs.getString(key(host), null) ?: return null
        return try {
            val bytes = Base64.decode(packed, Base64.NO_WRAP)
            if (bytes.size <= IV_BYTES) return null
            val iv = bytes.copyOfRange(0, IV_BYTES)
            val body = bytes.copyOfRange(IV_BYTES, bytes.size)
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, secretKey(), GCMParameterSpec(TAG_BITS, iv))
            String(cipher.doFinal(body), Charsets.UTF_8)
        } catch (_: Exception) {
            // A restored backup or a reset Keystore cannot decrypt old tokens: pair again.
            clear(host)
            null
        }
    }

    @SuppressLint("ApplySharedPref") // a pairing token must be on disk before doPair() returns
    fun set(host: String, token: String) {
        try {
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.ENCRYPT_MODE, secretKey())
            val packed = cipher.iv + cipher.doFinal(token.toByteArray(Charsets.UTF_8))
            prefs.edit().putString(key(host), Base64.encodeToString(packed, Base64.NO_WRAP)).commit()
        } catch (_: Exception) {
            // Never crash the app if secure storage is temporarily unavailable.
        }
    }

    @SuppressLint("ApplySharedPref") // revocation and unpair must not be lost on a quick process kill
    fun clear(host: String) {
        prefs.edit().remove(key(host)).commit()
    }

    @Synchronized
    private fun secretKey(): SecretKey {
        val keyStore = KeyStore.getInstance(KEYSTORE).apply { load(null) }
        (keyStore.getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }

        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE)
        generator.init(
            KeyGenParameterSpec.Builder(
                ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build()
        )
        return generator.generateKey()
    }

    private fun key(host: String) = "token:$host"

    private companion object {
        const val PREFS = "phonedeck_secure"
        const val KEYSTORE = "AndroidKeyStore"
        const val ALIAS = "phonedeck-token-key"
        const val TRANSFORMATION = "AES/GCM/NoPadding"
        const val IV_BYTES = 12
        const val TAG_BITS = 128
    }
}
