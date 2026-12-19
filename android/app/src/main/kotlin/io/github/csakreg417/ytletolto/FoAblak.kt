package io.github.csakreg417.ytletolto

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.Settings
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import kotlin.concurrent.thread

/**
 * A főablak: a ytletöltő felülete (ugyanaz a weblap, mint számítógépen) egy böngészőablakban,
 * amelyet a telefonon futó program szolgál ki. Fölötte egy egyszerű tábla mutatja az indulást,
 * az engedélykérést és a hibákat.
 */
class FoAblak : Activity() {

    private lateinit var web: WebView
    private lateinit var tabla: LinearLayout
    private lateinit var tablaSzoveg: TextView
    private lateinit var gomb1: Button
    private lateinit var gomb2: Button

    private val beall by lazy { getSharedPreferences("ytl", Context.MODE_PRIVATE) }
    private val figyelo = Runnable { runOnUiThread { frissit() } }
    private var betoltottPort = 0
    private var lapKesz = false
    private var varoLink: String? = null
    private var engedelyreVar = false
    private var elindult = false
    private var lathato = false

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val keret = FrameLayout(this)
        web = WebView(this)
        keret.addView(web, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))

        val s = resources.displayMetrics.density
        tabla = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(Color.WHITE)
            setPadding((28 * s).toInt(), (28 * s).toInt(), (28 * s).toInt(), (28 * s).toInt())
            isClickable = true
        }
        val cim = TextView(this).apply {
            text = "ytletöltő"
            textSize = 26f
            setTextColor(getColor(R.color.piros))
            gravity = Gravity.CENTER
        }
        tablaSzoveg = TextView(this).apply {
            textSize = 16f
            setTextColor(Color.DKGRAY)
            gravity = Gravity.CENTER
            setPadding(0, (18 * s).toInt(), 0, (18 * s).toInt())
        }
        gomb1 = Button(this)
        gomb2 = Button(this)
        tabla.addView(cim, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        tabla.addView(tablaSzoveg, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        tabla.addView(gomb1, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
        tabla.addView(gomb2, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
        keret.addView(tabla, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        setContentView(keret)

        // Csak a fejlesztői (próba) változatban: a gépi próba így éri el a felületet.
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0) WebView.setWebContentsDebuggingEnabled(true)
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        web.webChromeClient = WebChromeClient()   // a felület megerősítő ablakaihoz (pl. törlés)
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val u = request.url
                if (u.scheme == "ytl") {
                    if (u.host == "belepes") startActivityForResult(Intent(this@FoAblak, BelepesAblak::class.java), 1)
                    return true
                }
                if (u.host == "127.0.0.1" && u.port == Szerver.port) {
                    if (u.path == "/fajl") {
                        megnyit(u.getQueryParameter("ut").orEmpty())
                        return true
                    }
                    return false
                }
                // Külső link (pl. a súgóból): a telefon böngészőjében nyílik meg.
                try { startActivity(Intent(Intent.ACTION_VIEW, u)) } catch (e: ActivityNotFoundException) { /* nincs mivel */ }
                return true
            }

            override fun onPageFinished(view: WebView, url: String) {
                lapKesz = true
                varoLink?.let { atad(it) }
            }
        }

        megosztott(intent)
        Szerver.kilepesKerve = false
        Szolgaltatas.ablakBezarva = false
        kezdes()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        megosztott(intent)
        Szolgaltatas.ablakBezarva = false
    }

    override fun onStart() {
        super.onStart()
        lathato = true
        Szerver.figyelok.add(figyelo)
        // Kilépés után újra megnyitották: indul újra, nem záródik be.
        if (elindult && Szerver.fazis == Szerver.Fazis.ALL && Szerver.kilepesKerve) {
            Szerver.kilepesKerve = false
            Szolgaltatas.ablakBezarva = false
            Szolgaltatas.indit(this)
        }
        frissit()
    }

    override fun onStop() {
        lathato = false
        Szerver.figyelok.remove(figyelo)
        super.onStop()
    }

    override fun onResume() {
        super.onResume()
        // Visszajött a beállításokból: ha megadta a tárhely-engedélyt, indulhat.
        if (engedelyreVar && Build.VERSION.SDK_INT >= 30 && Environment.isExternalStorageManager()) indul()
    }

    override fun onDestroy() {
        web.destroy()
        super.onDestroy()
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        moveTaskToBack(true)   // a letöltés a háttérben megy tovább; kilépni az értesítésből lehet
    }

    // ── engedélyek, indulás ──

    private fun kezdes() {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED &&
            !beall.getBoolean("ertesites_kerve", false)) {
            beall.edit().putBoolean("ertesites_kerve", true).apply()
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        } else {
            tarhely()
        }
    }

    private fun tarhely() {
        if (Build.VERSION.SDK_INT >= 30) {
            if (Environment.isExternalStorageManager() || beall.getBoolean("tarhely_nelkul", false)) {
                indul()
                return
            }
            engedelyreVar = true
            tablat(
                "A letöltött videók a telefon közös tárhelyére kerülnek.\n\n" +
                    "Ha megadod a „Hozzáférés az összes fájlhoz” engedélyt, bármelyik mappát (SD-kártyát is) " +
                    "választhatod, és újratelepítés után is folytatható a korábbi mappa.\n\n" +
                    "Nélküle is működik: akkor a Letöltések/ytletolto mappába ment.",
                "Engedély megadása", {
                    try {
                        startActivity(Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, Uri.parse("package:$packageName")))
                    } catch (e: ActivityNotFoundException) {
                        try { startActivity(Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION)) } catch (e2: ActivityNotFoundException) { indul() }
                    }
                },
                "Folytatás engedély nélkül", {
                    beall.edit().putBoolean("tarhely_nelkul", true).apply()
                    indul()
                }
            )
        } else if (checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.WRITE_EXTERNAL_STORAGE), 2)
        } else {
            indul()
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        if (requestCode == 1) tarhely() else if (requestCode == 2) indul()
    }

    private fun indul() {
        engedelyreVar = false
        elindult = true
        Szolgaltatas.indit(this)
        frissit()
    }

    /** A kiszolgáló állapotához igazítja a képernyőt. */
    private fun frissit() {
        if (!elindult) return
        when (Szerver.fazis) {
            Szerver.Fazis.FUT -> {
                if (betoltottPort != Szerver.port) {
                    betoltottPort = Szerver.port
                    lapKesz = false
                    CookieManager.getInstance().setCookie(Szerver.cim, Szerver.suti + "; Path=/")
                    val link = varoLink
                    varoLink = null
                    web.loadUrl(Szerver.cim + "/" + (if (link != null) "#cel=" + Uri.encode(link) else ""))
                }
                tabla.visibility = View.GONE
            }
            Szerver.Fazis.HIBA -> {
                betoltottPort = 0
                tablat(Szerver.uzenet, "Újra", { Szolgaltatas.indit(this) }, null, null)
            }
            Szerver.Fazis.ALL -> {
                betoltottPort = 0
                if (Szerver.kilepesKerve) {
                    finishAndRemoveTask()
                } else {
                    tablat("Indul…", null, null, null, null)
                    // Ha az indítás egy épp befejeződő leállással ütközött, kis idő múlva újra kéri.
                    web.postDelayed({
                        if (lathato && !isFinishing && Szerver.fazis == Szerver.Fazis.ALL && !Szerver.kilepesKerve) Szolgaltatas.indit(this)
                    }, 2000)
                }
            }
            else -> {
                betoltottPort = 0
                tablat(Szerver.uzenet, null, null, null, null)
            }
        }
    }

    private fun tablat(szoveg: String, f1: String?, m1: (() -> Unit)?, f2: String?, m2: (() -> Unit)?) {
        tablaSzoveg.text = szoveg
        gomb1.visibility = if (f1 != null) View.VISIBLE else View.GONE
        gomb1.text = f1
        gomb1.setOnClickListener { m1?.invoke() }
        gomb2.visibility = if (f2 != null) View.VISIBLE else View.GONE
        gomb2.text = f2
        gomb2.setOnClickListener { m2?.invoke() }
        tabla.visibility = View.VISIBLE
    }

    // ── megosztott link, belépés, fájl megnyitása ──

    /** Más alkalmazásból (pl. YouTube) megosztott szövegből az első link a letöltő mezőjébe. */
    private fun megosztott(i: Intent?) {
        if (i?.action != Intent.ACTION_SEND) return
        val szoveg = i.getStringExtra(Intent.EXTRA_TEXT) ?: return
        val link = Regex("""https?://\S+""").find(szoveg)?.value ?: return
        i.action = Intent.ACTION_MAIN   // elforgatáskor, újranyitáskor ne adja át még egyszer
        if (lapKesz) atad(link) else varoLink = link
    }

    private fun atad(link: String) {
        varoLink = null
        web.evaluateJavascript("window.ytlCel && window.ytlCel(" + JSONObject.quote(link) + ")", null)
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode != 1) return
        // A belépőablak ugyanazt a sütitárat használja: a „Belépés törlése” a miénket is törli.
        if (Szerver.fazis == Szerver.Fazis.FUT) {
            CookieManager.getInstance().setCookie(Szerver.cim, Szerver.suti + "; Path=/")
        }
        if (resultCode != RESULT_OK || data == null) return
        val ut = data.getStringExtra(BelepesAblak.SUTIFAJL).orEmpty()
        web.evaluateJavascript("window.ytlSutifajl && window.ytlSutifajl(" + JSONObject.quote(ut) + ")", null)
        Toast.makeText(this, if (ut.isEmpty()) "A belépés törölve." else "Belépés megjegyezve.", Toast.LENGTH_LONG).show()
    }

    /** A letöltött fájl megnyitása a telefon lejátszójában. */
    private fun megnyit(viszonylagos: String) {
        if (viszonylagos.isEmpty()) return
        thread {
            try {
                val mappa = JSONObject(Szerver.keres("/api/info").second).getString("mappa")
                beall.edit().putString("mappa", mappa).apply()   // a fájlátadó ezen belül ad ki fájlt
                val cim = FajlAdo.cim(this, viszonylagos)
                val i = Intent(Intent.ACTION_VIEW)
                    .setDataAndType(cim, FajlAdo.tipus(viszonylagos))
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                runOnUiThread {
                    try {
                        startActivity(Intent.createChooser(i, "Megnyitás ezzel"))
                    } catch (e: ActivityNotFoundException) {
                        Toast.makeText(this, "Nincs alkalmazás, amely megnyitná.", Toast.LENGTH_LONG).show()
                    }
                }
            } catch (e: Exception) {
                runOnUiThread { Toast.makeText(this, "Nem sikerült megnyitni: " + e.message, Toast.LENGTH_LONG).show() }
            }
        }
    }
}
