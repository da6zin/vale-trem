package br.dav.valetrem

import android.annotation.SuppressLint
import android.app.Activity
import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.util.UUID

class MainActivity : Activity() {
    private lateinit var ui: WebView
    private lateinit var vale: WebView
    private lateinit var cofre: Cofre
    private lateinit var btnApp: TextView
    private lateinit var btnVale: TextView
    private lateinit var btnPreencher: TextView
    private var valeAberto = false
    private var valeCarregado = false
    private val nonce = UUID.randomUUID().toString().replace("-", "")
    private val siteVale = "https://tremdepassageiros.vale.com"
    private val hostVale = "tremdepassageiros.vale.com"

    @SuppressLint("SetJavaScriptEnabled", "AddJavascriptInterface")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        cofre = Cofre(this)
        window.statusBarColor = Color.parseColor("#0B1620")
        window.navigationBarColor = Color.parseColor("#12222F")
        WebView.setWebContentsDebuggingEnabled(true)

        ui = WebView(this)
        configurar(ui.settings)
        ui.setBackgroundColor(Color.parseColor("#0B1620"))
        ui.addJavascriptInterface(PonteApp(), "Nativo")
        ui.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean {
                val u = r.url.toString()
                if (u.startsWith("file:///android_asset/")) return false
                try { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(u))) } catch (e: Exception) { }
                return true
            }
        }
        ui.loadUrl("file:///android_asset/app.html")

        vale = WebView(this)
        configurar(vale.settings)
        vale.settings.userAgentString = vale.settings.userAgentString.replace("; wv", "")
        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().setAcceptThirdPartyCookies(vale, true)
        vale.addJavascriptInterface(PonteVale(), "ValeNativo")
        vale.visibility = View.GONE
        vale.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean {
                val esq = r.url.scheme ?: ""
                if (esq == "http" || esq == "https") return false
                try { startActivity(Intent(Intent.ACTION_VIEW, r.url)) } catch (e: Exception) { }
                return true
            }
            override fun onPageFinished(v: WebView, url: String) {
                injetar()
            }
        }

        val area = FrameLayout(this)
        area.addView(ui, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        area.addView(vale, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))

        btnApp = botao("📡  Painel") { mostrar(false) }
        btnVale = botao("🚆  Site da Vale") { mostrar(true) }
        btnPreencher = botao("▶  Preencher") {
            js(vale, "window.__valePreencher && window.__valePreencher()")
        }
        btnPreencher.visibility = View.GONE
        val barra = LinearLayout(this)
        barra.orientation = LinearLayout.HORIZONTAL
        barra.setBackgroundColor(Color.parseColor("#12222F"))
        for (b in listOf(btnApp, btnVale, btnPreencher)) {
            barra.addView(b, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        }

        val raiz = LinearLayout(this)
        raiz.orientation = LinearLayout.VERTICAL
        raiz.setBackgroundColor(Color.parseColor("#0B1620"))
        raiz.addView(area, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        raiz.addView(barra, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        setContentView(raiz)
        mostrar(false)
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun configurar(s: WebSettings) {
        s.javaScriptEnabled = true
        s.domStorageEnabled = true
        s.mediaPlaybackRequiresUserGesture = true
    }

    private fun botao(txt: String, ao: () -> Unit): TextView {
        val t = TextView(this)
        t.text = txt
        t.gravity = Gravity.CENTER
        t.textSize = 14f
        t.setTextColor(Color.WHITE)
        t.setPadding(0, 30, 0, 30)
        t.setOnClickListener { ao() }
        return t
    }

    private fun mostrar(paraVale: Boolean) {
        valeAberto = paraVale
        ui.visibility = if (paraVale) View.GONE else View.VISIBLE
        vale.visibility = if (paraVale) View.VISIBLE else View.GONE
        btnPreencher.visibility = if (paraVale) View.VISIBLE else View.GONE
        btnApp.setTextColor(Color.parseColor(if (paraVale) "#8FA3B3" else "#F4B51E"))
        btnVale.setTextColor(Color.parseColor(if (paraVale) "#F4B51E" else "#8FA3B3"))
        if (paraVale && !valeCarregado) {
            valeCarregado = true
            vale.loadUrl(siteVale)
        }
    }

    private fun js(w: WebView, codigo: String) {
        runOnUiThread { w.evaluateJavascript(codigo, null) }
    }

    private fun injetar() {
        try {
            val base = assets.open("vale.js").bufferedReader().use { it.readText() }
            js(vale, base.replace("__NONCE__", nonce))
        } catch (e: Exception) {
        }
    }

    private fun noSiteDaVale(): Boolean {
        val h = Uri.parse(vale.url ?: "").host ?: return false
        return h == hostVale
    }

    private fun desbloquear() {
        val km = getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager
        if (!km.isDeviceSecure) {
            Toast.makeText(this, "Configure um PIN, padrão ou digital no celular para usar o cofre.", Toast.LENGTH_LONG).show()
            return
        }
        @Suppress("DEPRECATION")
        val i = km.createConfirmDeviceCredentialIntent("Cofre do Trem Vale", "Confirme que é você para usar o cartão salvo")
        if (i != null) {
            @Suppress("DEPRECATION")
            startActivityForResult(i, 77)
        }
    }

    @Suppress("DEPRECATION", "OVERRIDE_DEPRECATION")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == 77 && resultCode == RESULT_OK) {
            val c = "window.__desbloqueado && window.__desbloqueado()"
            js(ui, c)
            js(vale, c)
        }
    }

    @Suppress("DEPRECATION", "OVERRIDE_DEPRECATION")
    override fun onBackPressed() {
        if (valeAberto) {
            if (vale.canGoBack()) vale.goBack() else mostrar(false)
        } else {
            super.onBackPressed()
        }
    }

    private fun json(status: String, valor: String = ""): String {
        val o = JSONObject()
        o.put("s", status)
        o.put("v", valor)
        return o.toString()
    }

    /** Ponte da tela do app (arquivo local do proprio app). */
    inner class PonteApp {
        @JavascriptInterface
        fun guardar(nome: String, valor: String, seguro: Boolean): String = cofre.guardar(nome, valor, seguro)

        @JavascriptInterface
        fun ler(nome: String): String {
            val (s, v) = cofre.ler(nome)
            return json(s, v)
        }

        @JavascriptInterface
        fun existe(nome: String): Boolean = cofre.existe(nome)

        @JavascriptInterface
        fun apagar(nome: String) = cofre.apagar(nome)

        @JavascriptInterface
        fun desbloquear() = runOnUiThread { this@MainActivity.desbloquear() }

        @JavascriptInterface
        fun abrirVale(compraJson: String) {
            cofre.guardar("compra", compraJson, false)
            runOnUiThread { mostrar(true) }
        }

        @JavascriptInterface
        fun abrirLink(url: String) {
            runOnUiThread {
                try { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } catch (e: Exception) { }
            }
        }
    }

    /** Ponte do site da Vale: so da o minimo e so responde com o codigo secreto desta abertura do app. */
    inner class PonteVale {
        private fun ok(n: String): Boolean {
            var r = false
            val trava = java.util.concurrent.CountDownLatch(1)
            runOnUiThread {
                r = n == nonce && noSiteDaVale()
                trava.countDown()
            }
            trava.await()
            return r
        }

        @JavascriptInterface
        fun expandir(n: String, atalho: String): String {
            if (!ok(n)) return json("none")
            val nome = "at_" + atalho.lowercase().removePrefix("@")
            val (s, v) = cofre.ler(nome)
            return json(s, v)
        }

        @JavascriptInterface
        fun compra(n: String): String {
            if (!ok(n)) return json("none")
            val (s, v) = cofre.ler("compra")
            return json(s, v)
        }

        @JavascriptInterface
        fun desbloquear(n: String) {
            if (ok(n)) runOnUiThread { this@MainActivity.desbloquear() }
        }
    }
}
