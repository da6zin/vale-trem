package br.dav.valetrem

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.security.keystore.UserNotAuthenticatedException
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Cofre criptografado so neste celular (Android Keystore, AES-256-GCM).
 * - "geral": passageiros, token do GitHub... criptografado, abre sozinho.
 * - "seguro": numero do cartao. A chave so funciona por 5 minutos depois que voce confirma
 *   o PIN, padrao ou digital do celular. Nada disso sai do aparelho.
 */
class Cofre(ctx: Context) {
    private val prefs = ctx.getSharedPreferences("cofre", Context.MODE_PRIVATE)
    private val ks: KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private fun alias(seguro: Boolean) = if (seguro) "vale_seguro" else "vale_geral"

    private fun chave(seguro: Boolean): SecretKey {
        val a = alias(seguro)
        (ks.getKey(a, null) as? SecretKey)?.let { return it }
        val b = KeyGenParameterSpec.Builder(a, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
        if (seguro) {
            b.setUserAuthenticationRequired(true)
            @Suppress("DEPRECATION")
            b.setUserAuthenticationValidityDurationSeconds(300)
        }
        val g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        g.init(b.build())
        return g.generateKey()
    }

    /** Devolve "ok", "lock" (confirme o PIN/digital), "semtela" (celular sem bloqueio de tela) ou "erro:...". */
    fun guardar(nome: String, valor: String, seguro: Boolean): String {
        return try {
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.ENCRYPT_MODE, chave(seguro))
            val ct = c.doFinal(valor.toByteArray(Charsets.UTF_8))
            prefs.edit()
                .putString(nome, Base64.encodeToString(c.iv + ct, Base64.NO_WRAP))
                .putBoolean("$nome#s", seguro)
                .apply()
            "ok"
        } catch (e: UserNotAuthenticatedException) {
            "lock"
        } catch (e: KeyPermanentlyInvalidatedException) {
            ks.deleteEntry(alias(seguro))
            "erro:a chave foi invalidada (mudou o bloqueio de tela?). Tente de novo."
        } catch (e: Exception) {
            val m = (e.message ?: "") + (e.cause?.message ?: "")
            if (m.contains("lock screen", ignoreCase = true) || m.contains("secure", ignoreCase = true)) "semtela"
            else "erro:" + e.javaClass.simpleName
        }
    }

    /** Retorna Pair(status, valor). status: "ok", "none", "lock" ou "erro:...". */
    fun ler(nome: String): Pair<String, String> {
        val b64 = prefs.getString(nome, null) ?: return Pair("none", "")
        val seguro = prefs.getBoolean("$nome#s", false)
        return try {
            val tudo = Base64.decode(b64, Base64.NO_WRAP)
            val iv = tudo.copyOfRange(0, 12)
            val ct = tudo.copyOfRange(12, tudo.size)
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.DECRYPT_MODE, chave(seguro), GCMParameterSpec(128, iv))
            Pair("ok", String(c.doFinal(ct), Charsets.UTF_8))
        } catch (e: UserNotAuthenticatedException) {
            Pair("lock", "")
        } catch (e: KeyPermanentlyInvalidatedException) {
            ks.deleteEntry(alias(seguro))
            prefs.edit().remove(nome).remove("$nome#s").apply()
            Pair("none", "")
        } catch (e: Exception) {
            Pair("erro:" + e.javaClass.simpleName, "")
        }
    }

    fun apagar(nome: String) {
        prefs.edit().remove(nome).remove("$nome#s").apply()
    }

    fun existe(nome: String) = prefs.contains(nome)
}
