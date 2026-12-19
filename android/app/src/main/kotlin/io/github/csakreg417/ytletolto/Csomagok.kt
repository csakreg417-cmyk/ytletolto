package io.github.csakreg417.ytletolto

import android.content.Context
import android.os.Build
import android.system.Os
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.zip.ZipFile

/**
 * A mellékelt programok előkészítése a telefonon.
 *
 * Az APK natív könyvtárai között érkezik a Python indítója (libpython.so), a QuickJS (libqjs.so),
 * az ffmpeg és az ffprobe (libffmpeg.so, libffprobe.so), valamint két zip (libpython.zip.so,
 * libffmpeg.zip.so) a hozzájuk tartozó könyvtárakkal. Androidon program csak a telepített natív
 * könyvtárak mappájából indítható, ezért a programok ott maradnak; a zipek tartalma az alkalmazás
 * saját mappájába kerül, és az LD_LIBRARY_PATH / PYTHONHOME mutat rá.
 */
object Csomagok {

    class Kornyezet(val python: File, val program: File, val progMappa: File, val env: Map<String, String>)

    fun elokeszit(ctx: Context, jelzes: (String) -> Unit): Kornyezet {
        val konyvtarak = File(ctx.applicationInfo.nativeLibraryDir)
        val python = File(konyvtarak, "libpython.so")
        if (!python.isFile) {
            throw IllegalStateException(
                "A telepítés hiányos: ehhez a telefonhoz (" + Build.SUPPORTED_ABIS.joinToString() +
                    ") nincs Python az alkalmazásban."
            )
        }

        val alap = File(ctx.noBackupFilesDir, "csomag")
        val pyMappa = File(alap, "python")
        val ffMappa = File(alap, "ffmpeg")
        kibont(File(konyvtarak, "libpython.zip.so"), pyMappa) { jelzes("Első indítás: a Python kicsomagolása…") }
        kibont(File(konyvtarak, "libffmpeg.zip.so"), ffMappa) { jelzes("Első indítás: az ffmpeg kicsomagolása…") }

        // A program és a felület: mindig az alkalmazásban lévő példány (a beállítások fájlja marad).
        val prog = File(ctx.filesDir, "prog").apply { mkdirs() }
        prog.listFiles()?.forEach { if (it.isFile && (it.name.endsWith(".py") || it.name.endsWith(".html"))) it.delete() }
        var program: File? = null
        for (nev in ctx.assets.list("prog").orEmpty()) {
            val cel = File(prog, nev)
            ctx.assets.open("prog/$nev").use { be -> cel.outputStream().use { be.copyTo(it) } }
            if (nev.endsWith(".py")) program = cel
        }
        if (program == null) throw IllegalStateException("A telepítés hiányos: nincs benne a program.")

        // A program a mellette lévő "eszkozok" mappában keresi a segédprogramokat. Hivatkozások
        // mutatnak a natív könyvtárak közé: azokon át futtathatók, és a nevük a megszokott.
        val eszkozok = File(prog, "eszkozok")
        eszkozok.deleteRecursively()
        eszkozok.mkdirs()
        for ((nev, lib) in listOf("ffmpeg" to "libffmpeg.so", "ffprobe" to "libffprobe.so", "qjs" to "libqjs.so")) {
            val forras = File(konyvtarak, lib)
            if (forras.isFile) Os.symlink(forras.absolutePath, File(eszkozok, nev).absolutePath)
        }

        // A yt-dlp egy fájl (Python-csomag), írható helyen, hogy frissíteni tudja magát. Az alkalmazás
        // frissítésekor a vele érkező példány kerül a helyére.
        val ytdlp = File(ctx.filesDir, "ytdlp/yt-dlp")
        val beall = ctx.getSharedPreferences("ytl", Context.MODE_PRIVATE)
        val telepitve = ctx.packageManager.getPackageInfo(ctx.packageName, 0).lastUpdateTime
        if (!ytdlp.isFile || beall.getLong("ytdlp_telepites", 0) != telepitve) {
            val id = ctx.resources.getIdentifier("ytdlp", "raw", ctx.packageName)
            if (id == 0) throw IllegalStateException("A telepítés hiányos: nincs benne a yt-dlp.")
            ytdlp.parentFile?.mkdirs()
            val ideigl = File(ytdlp.path + ".uj")
            ctx.resources.openRawResource(id).use { be -> ideigl.outputStream().use { be.copyTo(it) } }
            if (!ideigl.renameTo(ytdlp)) throw IllegalStateException("Nem sikerült a yt-dlp elhelyezése.")
            beall.edit().putLong("ytdlp_telepites", telepitve).apply()
        }

        val otthon = File(ctx.filesDir, "otthon").apply { mkdirs() }
        val env = mapOf(
            "LD_LIBRARY_PATH" to listOf(File(pyMappa, "usr/lib"), File(ffMappa, "usr/lib"), konyvtarak)
                .joinToString(":") { it.absolutePath },
            "PYTHONHOME" to File(pyMappa, "usr").absolutePath,
            "SSL_CERT_FILE" to File(pyMappa, "usr/etc/tls/cert.pem").absolutePath,
            "PATH" to eszkozok.absolutePath + ":" + (System.getenv("PATH") ?: "/system/bin"),
            "HOME" to otthon.absolutePath,
            "TMPDIR" to ctx.cacheDir.absolutePath,
            "XDG_CACHE_HOME" to ctx.cacheDir.absolutePath,
            "PYTHONUNBUFFERED" to "1",
            "PYTHONUTF8" to "1",
            "YTL_ANDROID" to "1",
            "YTL_PYTHON" to python.absolutePath,
            "YTL_YTDLP" to ytdlp.absolutePath,
            "YTL_STDIN_FIGYEL" to "1",
        )
        return Kornyezet(python, program, prog, env)
    }

    /** A zip kibontása; kész, ha a jelölőfájl a zip méretét és dátumát őrzi (frissítéskor újra kibont). */
    private fun kibont(zip: File, cel: File, elotte: () -> Unit) {
        if (!zip.isFile) throw IllegalStateException("A telepítés hiányos: nincs " + zip.name)
        val jel = zip.length().toString() + "-" + zip.lastModified()
        val jelolo = File(cel, ".kesz")
        if (jelolo.isFile && jelolo.readText() == jel) return
        elotte()
        cel.deleteRecursively()
        cel.mkdirs()
        val gyoker = cel.canonicalPath + File.separator
        val linkek = hivatkozasok(zip)
        ZipFile(zip).use { z ->
            for (e in z.entries()) {
                val ki = File(cel, e.name)
                if (!(ki.canonicalPath + File.separator).startsWith(gyoker)) continue   // a mappán kívülre nem ír
                if (e.isDirectory) {
                    ki.mkdirs()
                    continue
                }
                ki.parentFile?.mkdirs()
                if (e.name in linkek) {
                    val hova = z.getInputStream(e).use { it.readBytes().toString(Charsets.UTF_8) }
                    ki.delete()
                    Os.symlink(hova, ki.absolutePath)
                } else {
                    z.getInputStream(e).use { be -> ki.outputStream().use { be.copyTo(it, 1 shl 16) } }
                }
            }
        }
        jelolo.writeText(jel)
    }

    /**
     * A zipben szimbolikus hivatkozásként tárolt bejegyzések nevei. A Java zip-olvasója ezt nem
     * mutatja meg, ezért a zip tartalomjegyzékéből (central directory) olvassuk ki a Unix-módot.
     */
    private fun hivatkozasok(zip: File): Set<String> {
        val ki = HashSet<String>()
        RandomAccessFile(zip, "r").use { f ->
            val hossz = f.length()
            val farok = ByteArray(minOf(hossz, 65557L).toInt())
            f.seek(hossz - farok.size)
            f.readFully(farok)
            var i = farok.size - 22
            while (i >= 0 && !(farok[i] == 0x50.toByte() && farok[i + 1] == 0x4b.toByte() &&
                    farok[i + 2] == 0x05.toByte() && farok[i + 3] == 0x06.toByte())) i--
            if (i < 0) return ki
            val vege = ByteBuffer.wrap(farok).order(ByteOrder.LITTLE_ENDIAN)
            val meret = vege.getInt(i + 12).toLong() and 0xffffffffL
            val kezdet = hossz - farok.size + i - meret
            if (meret <= 0 || meret > 64L * 1024 * 1024 || kezdet < 0) return ki
            val jegyzek = ByteArray(meret.toInt())
            f.seek(kezdet)
            f.readFully(jegyzek)
            val b = ByteBuffer.wrap(jegyzek).order(ByteOrder.LITTLE_ENDIAN)
            var p = 0
            while (p + 46 <= jegyzek.size && b.getInt(p) == 0x02014b50) {
                val nevHossz = b.getShort(p + 28).toInt() and 0xffff
                val extraHossz = b.getShort(p + 30).toInt() and 0xffff
                val megjHossz = b.getShort(p + 32).toInt() and 0xffff
                val mod = (b.getInt(p + 38) ushr 16) and 0xF000
                if (p + 46 + nevHossz > jegyzek.size) break
                if (mod == 0xA000) ki.add(String(jegyzek, p + 46, nevHossz, Charsets.UTF_8))
                p += 46 + nevHossz + extraHossz + megjHossz
            }
        }
        return ki
    }
}
