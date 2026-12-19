package io.github.csakreg417.ytletolto

import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import android.webkit.MimeTypeMap
import java.io.File
import java.io.FileNotFoundException

/**
 * A letöltött fájlok átadása más alkalmazásnak (lejátszónak) megnyitásra. Csak a mentési mappán
 * belüli fájlt ad ki, csak olvasásra, és csak annak, akinek az alkalmazás épp engedélyt adott rá.
 */
class FajlAdo : ContentProvider() {

    companion object {
        fun cim(ctx: Context, viszonylagos: String): Uri = Uri.Builder()
            .scheme("content")
            .authority(ctx.packageName + ".fajlok")
            .encodedPath("/" + viszonylagos.split('/').joinToString("/") { Uri.encode(it) })
            .build()

        fun tipus(nev: String): String {
            val veg = nev.substringAfterLast('.', "").lowercase()
            return MimeTypeMap.getSingleton().getMimeTypeFromExtension(veg) ?: when (veg) {
                "mkv" -> "video/x-matroska"
                "opus" -> "audio/ogg"
                "flac" -> "audio/flac"
                "m4a" -> "audio/mp4"
                "vtt", "srt" -> "text/plain"
                else -> "application/octet-stream"
            }
        }
    }

    private fun fajl(uri: Uri): File {
        val gyoker = context?.getSharedPreferences("ytl", Context.MODE_PRIVATE)?.getString("mappa", null)
            ?: throw FileNotFoundException("nincs mentési mappa")
        val alap = File(gyoker).canonicalFile
        val f = File(alap, uri.path.orEmpty().trimStart('/')).canonicalFile
        if (!f.path.startsWith(alap.path + File.separator) || !f.isFile) throw FileNotFoundException(uri.toString())
        return f
    }

    override fun onCreate(): Boolean = true

    override fun getType(uri: Uri): String = tipus(uri.lastPathSegment.orEmpty())

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor =
        ParcelFileDescriptor.open(fajl(uri), ParcelFileDescriptor.MODE_READ_ONLY)

    override fun query(uri: Uri, projection: Array<out String>?, selection: String?,
                       selectionArgs: Array<out String>?, sortOrder: String?): Cursor {
        val f = fajl(uri)
        val oszlopok = projection ?: arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE)
        val c = MatrixCursor(oszlopok, 1)
        c.addRow(oszlopok.map {
            when (it) {
                OpenableColumns.DISPLAY_NAME -> f.name
                OpenableColumns.SIZE -> f.length()
                else -> null
            }
        })
        return c
    }

    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?): Int = 0
    override fun update(uri: Uri, values: ContentValues?, selection: String?, selectionArgs: Array<out String>?): Int = 0
}
