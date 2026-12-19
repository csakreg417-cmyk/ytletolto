package io.github.csakreg417.ytletolto

import android.content.Context
import android.content.pm.ApplicationInfo
import android.util.Log
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.SecureRandom
import java.util.concurrent.CopyOnWriteArraySet
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/**
 * A Python-program (a ytletöltő kiszolgálója) futtatása a telefonon.
 *
 * A kiszolgáló csak a 127.0.0.1 címen figyel. Mivel a telefonon más alkalmazások is elérik ezt a
 * címet, minden indításkor véletlen jelszót kap (YTL_JELSZO): az alkalmazás belép vele, és a kapott
 * sütit adja a saját böngészőablakának. Jelszó nélkül a kiszolgáló semmit nem ad ki.
 */
object Szerver {
    enum class Fazis { ALL, ELOKESZIT, INDUL, FUT, HIBA }

    private const val TAG = "ytletolto"
    private val CIM_RE = Regex("""fut: http://127\.0\.0\.1:(\d+)/""")

    @Volatile var fazis = Fazis.ALL
        private set
    @Volatile var uzenet = ""
        private set
    @Volatile var port = 0
        private set
    /** A belépés sütije ("ytl=…"), ezt kapja a böngészőablak és minden saját kérés. */
    @Volatile var suti = ""
        private set
    /** A felhasználó a Kilépést választotta: az ablak is bezárul. */
    @Volatile var kilepesKerve = false

    val figyelok = CopyOnWriteArraySet<Runnable>()
    val cim: String get() = "http://127.0.0.1:$port"

    private var proc: Process? = null
    @Volatile private var leallitas = false
    private val utolsoSorok = ArrayDeque<String>()

    private fun allit(f: Fazis, u: String) {
        fazis = f
        uzenet = u
        figyelok.forEach { it.run() }
    }

    @Synchronized
    fun indit(ctx: Context, alapMappa: File) {
        if (fazis == Fazis.ELOKESZIT || fazis == Fazis.INDUL || fazis == Fazis.FUT) return
        leallitas = false
        suti = ""
        port = 0
        allit(Fazis.ELOKESZIT, "Előkészítés…")
        val app = ctx.applicationContext
        thread(name = "ytl-indito") {
            try {
                futtat(app, alapMappa)
            } catch (e: Throwable) {
                Log.e(TAG, "indítás", e)
                allit(Fazis.HIBA, "Nem sikerült elindítani: " + (e.message ?: e.javaClass.simpleName))
            }
        }
    }

    private fun futtat(ctx: Context, alapMappa: File) {
        val k = Csomagok.elokeszit(ctx) { allit(Fazis.ELOKESZIT, it) }
        if (leallitas) {
            allit(Fazis.ALL, "")
            return
        }
        allit(Fazis.INDUL, "Indul… (az első indítás fél percig is eltarthat)")

        val jelszo = ByteArray(32).also { SecureRandom().nextBytes(it) }.joinToString("") { "%02x".format(it) }
        val pb = ProcessBuilder(k.python.absolutePath, k.program.absolutePath, "--nincs-bongeszo", "--port", "8765")
        pb.directory(k.progMappa)
        pb.redirectErrorStream(true)
        pb.environment().putAll(k.env)
        pb.environment()["YTL_ALAP_MAPPA"] = alapMappa.absolutePath
        pb.environment()["YTL_JELSZO"] = jelszo
        val p = pb.start()
        synchronized(this) { proc = p }
        synchronized(utolsoSorok) { utolsoSorok.clear() }

        // A program kimenete: ebből tudjuk meg, melyik porton indult el.
        p.inputStream.bufferedReader().useLines { sorok ->
            for (sor in sorok) {
                Log.i(TAG, sor)
                synchronized(utolsoSorok) {
                    utolsoSorok.addLast(sor)
                    while (utolsoSorok.size > 12) utolsoSorok.removeFirst()
                }
                val m = CIM_RE.find(sor)
                if (m != null && fazis == Fazis.INDUL) {
                    port = m.groupValues[1].toInt()
                    thread(name = "ytl-belepes") { belep(ctx, jelszo) }
                }
            }
        }
        val kod = p.waitFor()
        synchronized(this) { if (proc === p) proc = null }
        suti = ""
        if (leallitas) {
            allit(Fazis.ALL, "")
        } else {
            val vege = synchronized(utolsoSorok) { utolsoSorok.joinToString("\n") }
            allit(Fazis.HIBA, "A program leállt (kód: $kod).\n$vege")
        }
    }

    private fun belep(ctx: Context, jelszo: String) {
        try {
            val test = JSONObject().put("jelszo", jelszo).toString()
            val c = URL("$cim/api/belepes").openConnection() as HttpURLConnection
            c.connectTimeout = 5000
            c.readTimeout = 10000
            c.requestMethod = "POST"
            c.doOutput = true
            c.setRequestProperty("Content-Type", "application/json")
            c.outputStream.use { it.write(test.toByteArray()) }
            val kod = c.responseCode
            val fej = c.getHeaderField("Set-Cookie")
            c.disconnect()
            if (kod != 200 || fej == null) throw IllegalStateException("belépés: $kod")
            suti = fej.substringBefore(';')
            if (ctx.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0) {
                // Csak a fejlesztői (próba) változatban: a gépi próba innen tudja a címet és a jelszót.
                File(ctx.filesDir, "szerver.json")
                    .writeText(JSONObject().put("port", port).put("jelszo", jelszo).toString())
            }
            allit(Fazis.FUT, "")
        } catch (e: Exception) {
            Log.e(TAG, "belépés", e)
            allit(Fazis.HIBA, "A program elindult, de nem sikerült csatlakozni hozzá: " + e.message)
            synchronized(this) { proc }?.destroy()
        }
    }

    /** Kérés a kiszolgálóhoz a belépés sütijével; a válasz kódja és szövege. Háttérszálról hívandó. */
    fun keres(ut: String, test: String? = null, idokorlat: Int = 5000): Pair<Int, String> {
        val c = URL(cim + ut).openConnection() as HttpURLConnection
        try {
            c.connectTimeout = idokorlat
            c.readTimeout = idokorlat
            c.setRequestProperty("Cookie", suti)
            if (test != null) {
                c.requestMethod = "POST"
                c.doOutput = true
                c.setRequestProperty("Content-Type", "application/json")
                c.outputStream.use { it.write(test.toByteArray()) }
            }
            val kod = c.responseCode
            val folyam = if (kod < 400) c.inputStream else c.errorStream
            return kod to (folyam?.bufferedReader()?.use { it.readText() } ?: "")
        } finally {
            c.disconnect()
        }
    }

    /** Leállítja a futó letöltést és a kiszolgálót. Háttérszálról hívandó. */
    fun leallit() {
        leallitas = true
        val p = synchronized(this) { proc } ?: run {
            // Kicsomagolás közben még nincs mit leállítani: az indító szál a végén észreveszi.
            if (fazis != Fazis.ELOKESZIT) allit(Fazis.ALL, "")
            return
        }
        if (fazis == Fazis.FUT) {
            try { keres("/api/leallit", "{}", 3000) } catch (e: Exception) { /* úgyis leáll */ }
        }
        // A program figyeli a bemenetét: ha bezárul, a futó letöltéssel együtt kilép.
        try { p.outputStream.close() } catch (e: Exception) { /* mindegy */ }
        try {
            val t = thread { try { p.waitFor() } catch (e: InterruptedException) { /* időtúllépés */ } }
            t.join(TimeUnit.SECONDS.toMillis(4))
            if (t.isAlive) {
                p.destroy()
                t.interrupt()
            }
        } catch (e: Exception) {
            p.destroy()
        }
    }
}
