package io.github.csakreg417.ytletolto

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.Gravity
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.webkit.CookieManager
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import java.io.File

/**
 * Belépés a YouTube-ra az alkalmazás saját böngészőablakában, korhatáros videókhoz. A belépés
 * sütijei egy sütifájlba kerülnek (Netscape-formátum, ezt érti a yt-dlp) az alkalmazás saját,
 * más alkalmazás által nem olvasható mappájában; a fájl útját kapja vissza a főablak.
 */
class BelepesAblak : Activity() {

    companion object {
        const val SUTIFAJL = "sutifajl"
        private const val YT = "https://www.youtube.com"
        private const val KEZDO =
            "https://accounts.google.com/ServiceLogin?service=youtube&continue=https%3A%2F%2Fwww.youtube.com%2F"

        fun sutifajl(ctx: Context) = File(ctx.filesDir, "belepes/cookies.txt")

        /** A böngészőablak YouTube-sütijeiből sütifájl; hamis, ha nincs köztük belépést jelző. */
        fun ment(ctx: Context): Boolean {
            val sutik = CookieManager.getInstance().getCookie(YT).orEmpty()
            val parok = sutik.split(';').map { it.trim() }.filter { '=' in it }
            val nevek = parok.map { it.substringBefore('=') }
            if (nevek.none { it == "SAPISID" || it == "__Secure-3PAPISID" || it == "LOGIN_INFO" }) return false
            val lejar = System.currentTimeMillis() / 1000 + 365L * 24 * 3600
            val sorok = StringBuilder("# Netscape HTTP Cookie File\n# A ytletöltő írta a YouTube-belépés után.\n\n")
            for (p in parok) {
                val nev = p.substringBefore('=')
                val ertek = p.substringAfter('=')
                sorok.append(".youtube.com\tTRUE\t/\tTRUE\t").append(lejar).append('\t')
                    .append(nev).append('\t').append(ertek).append('\n')
            }
            val f = sutifajl(ctx)
            f.parentFile?.mkdirs()
            f.writeText(sorok.toString())
            return true
        }
    }

    private lateinit var web: WebView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val oszlop = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val sav = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(24, 8, 24, 8)
        }
        val felirat = TextView(this).apply {
            text = "Lépj be, aztán nyomd meg: Kész"
            textSize = 14f
        }
        val torol = Button(this).apply { text = "Belépés törlése" }
        val kesz = Button(this).apply { text = "Kész" }
        sav.addView(felirat, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        sav.addView(torol, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
        sav.addView(kesz, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
        web = WebView(this)
        oszlop.addView(sav, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        oszlop.addView(web, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        setContentView(oszlop)

        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        // A Google a beágyazott böngészőablakot nem engedi belépni; a szokásos mobil Chrome
        // azonosítóval (a "wv" jelölés nélkül) igen.
        web.settings.userAgentString = web.settings.userAgentString
            .replace("; wv)", ")").replace(Regex("""Version/\d+\.\d+\s"""), "")
        CookieManager.getInstance().setAcceptCookie(true)
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true)
        web.webViewClient = WebViewClient()
        web.loadUrl(KEZDO)

        kesz.setOnClickListener {
            CookieManager.getInstance().flush()
            if (ment(this)) {
                setResult(RESULT_OK, Intent().putExtra(SUTIFAJL, sutifajl(this).absolutePath))
                finish()
            } else {
                Toast.makeText(this, "Még nem vagy belépve a YouTube-ra.", Toast.LENGTH_LONG).show()
            }
        }
        torol.setOnClickListener {
            CookieManager.getInstance().removeAllCookies {
                CookieManager.getInstance().flush()
                sutifajl(this).delete()
                setResult(RESULT_OK, Intent().putExtra(SUTIFAJL, ""))
                finish()
            }
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (web.canGoBack()) web.goBack() else {
            setResult(RESULT_CANCELED)
            finish()
        }
    }

    override fun onDestroy() {
        web.destroy()
        super.onDestroy()
    }
}
