package io.github.csakreg417.ytletolto

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Environment
import android.os.IBinder
import android.os.PowerManager
import org.json.JSONObject
import java.io.File
import kotlin.concurrent.thread

/**
 * Előtérben futó szolgáltatás: ez tartja életben a kiszolgálót és a letöltést akkor is, ha a
 * képernyő kikapcsol vagy másik alkalmazás van elöl. Az értesítés mutatja az állapotot, a
 * „Kilépés” gombja mindent leállít.
 */
class Szolgaltatas : Service() {

    companion object {
        const val KILEP = "io.github.csakreg417.ytletolto.KILEP"
        private const val CSATORNA = "allapot"
        private const val ERTESITES = 1

        /** Az ablakot elsöpörték a futó alkalmazások közül: ha nincs letöltés, a szolgáltatás is leáll. */
        @Volatile var ablakBezarva = false

        fun indit(ctx: Context) {
            val i = Intent(ctx, Szolgaltatas::class.java)
            if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i) else ctx.startService(i)
        }

        /** Ide ment, amíg a felhasználó mást nem választ: Letöltések/ytletolto, ha írható. */
        fun alapMappa(ctx: Context): File {
            val kozos = File(
                Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "ytletolto"
            )
            if (irhato(kozos)) return kozos
            val sajat = ctx.getExternalFilesDir(null)
            if (sajat != null && irhato(sajat)) return sajat
            return File(ctx.filesDir, "letoltesek")
        }

        private fun irhato(mappa: File): Boolean = try {
            mappa.mkdirs()
            val proba = File(mappa, "proba-" + System.nanoTime() + ".tmp")
            val ok = proba.createNewFile()
            proba.delete()
            ok
        } catch (e: Exception) {
            false
        }
    }

    @Volatile private var megall = false
    private var figyeloSzal: Thread? = null
    private var szoveg = ""
    private var ebren: PowerManager.WakeLock? = null
    private var wifi: WifiManager.WifiLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        if (Build.VERSION.SDK_INT >= 26) {
            val cs = NotificationChannel(CSATORNA, "Állapot", NotificationManager.IMPORTANCE_LOW)
            cs.setShowBadge(false)
            getSystemService(NotificationManager::class.java).createNotificationChannel(cs)
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val ert = ertesites(szoveg.ifEmpty { "Indul…" })
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(ERTESITES, ert, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(ERTESITES, ert)
        }
        if (intent?.action == KILEP) {
            Szerver.kilepesKerve = true
            kilep(startId)
        } else {
            megall = false
            if (figyeloSzal?.isAlive != true) figyeloSzal = thread(name = "ytl-figyelo") { figyel() }
            Szerver.indit(this, alapMappa(this))
        }
        return START_NOT_STICKY
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        ablakBezarva = true   // a figyelő szál leállítja, amint nincs futó letöltés
    }

    override fun onDestroy() {
        megall = true
        zarak(false)
        thread { Szerver.leallit() }
        super.onDestroy()
    }

    /** Leállít mindent. Ha közben újra elindították (újabb indítási kérés jött), a szolgáltatás marad. */
    private fun kilep(inditas: Int) {
        megall = true
        thread(name = "ytl-kilepes") {
            Szerver.leallit()
            zarak(false)
            if (megall) {
                stopForeground(STOP_FOREGROUND_REMOVE)
                if (inditas >= 0) stopSelf(inditas) else stopSelf()
            }
        }
    }

    /** Pár másodpercenként megnézi, fut-e letöltés: ehhez igazítja az értesítést és az ébren tartást. */
    private fun figyel() {
        while (!megall) {
            try {
                Thread.sleep(2500)
            } catch (e: InterruptedException) {
                return
            }
            var fut = false
            var uj = when (Szerver.fazis) {
                Szerver.Fazis.ELOKESZIT, Szerver.Fazis.INDUL -> "Indul…"
                Szerver.Fazis.HIBA -> "Hiba történt, nyisd meg az alkalmazást"
                Szerver.Fazis.ALL -> "Leállt"
                Szerver.Fazis.FUT -> "Készen áll"
            }
            if (Szerver.fazis == Szerver.Fazis.FUT) {
                try {
                    val o = JSONObject(Szerver.keres("/api/allapot?tol=2000000000").second)
                    fut = o.optBoolean("fut")
                    if (fut) {
                        val h = o.optJSONObject("halad")
                        uj = if (o.optBoolean("lista")) {
                            "Listázás…"
                        } else {
                            val resz = if (h != null && h.optInt("osszes") > 1) "${h.optInt("elem")}/${h.optInt("osszes")}, " else ""
                            val szazalek = h?.optDouble("szazalek", 0.0) ?: 0.0
                            "Letöltés: $resz${szazalek.toInt()}%" + (h?.optString("fajl").orEmpty().let { if (it.isEmpty()) "" else " – $it" })
                        }
                    }
                } catch (e: Exception) {
                    // a kiszolgáló épp nem válaszol: a következő körben újra megnézzük
                }
            }
            zarak(fut)
            if (uj != szoveg && !megall) {
                szoveg = uj
                getSystemService(NotificationManager::class.java).notify(ERTESITES, ertesites(uj))
            }
            if (ablakBezarva && !fut && !megall &&
                (Szerver.fazis == Szerver.Fazis.FUT || Szerver.fazis == Szerver.Fazis.HIBA || Szerver.fazis == Szerver.Fazis.ALL)) {
                kilep(-1)
            }
        }
    }

    /** Letöltés közben a telefon ne aludjon el, és a wifi maradjon élénk. */
    @Synchronized
    private fun zarak(kell: Boolean) {
        if (kell) {
            if (ebren == null) {
                ebren = (getSystemService(Context.POWER_SERVICE) as PowerManager)
                    .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "ytletolto:letoltes").apply { acquire() }
            }
            if (wifi == null) {
                wifi = (applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager)
                    .createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "ytletolto:letoltes").apply { acquire() }
            }
        } else {
            try { ebren?.release() } catch (e: Exception) { /* már elengedve */ }
            try { wifi?.release() } catch (e: Exception) { /* már elengedve */ }
            ebren = null
            wifi = null
        }
    }

    private fun ertesites(szoveg: String): Notification {
        val valtozatlan = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        val megnyit = PendingIntent.getActivity(
            this, 0, Intent(this, FoAblak::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), valtozatlan
        )
        val kilep = PendingIntent.getService(
            this, 1, Intent(this, Szolgaltatas::class.java).setAction(KILEP), valtozatlan
        )
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, CSATORNA)
        else @Suppress("DEPRECATION") Notification.Builder(this)
        b.setSmallIcon(R.drawable.ikon_ertesites)
            .setContentTitle("ytletöltő")
            .setContentText(szoveg)
            .setContentIntent(megnyit)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setColor(getColor(R.color.piros))
            .addAction(Notification.Action.Builder(null, "Kilépés", kilep).build())
        return b.build()
    }
}
