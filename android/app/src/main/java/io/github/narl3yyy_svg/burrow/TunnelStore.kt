package io.github.narl3yyy_svg.burrow

import android.content.Context
import java.io.File
import java.io.FileOutputStream
import java.io.IOException

/**
 * Tunnel configs as `<name>.conf` files in the app's private storage, which
 * no other app can read. Writes go to a temporary file that is synced and
 * renamed, so a crash never leaves half a key on disk.
 */
class TunnelStore(private val dir: File) {
    init {
        dir.mkdirs()
    }

    fun names(): List<String> =
        (dir.list() ?: emptyArray())
            .filter { it.endsWith(SUFFIX) }
            .map { it.removeSuffix(SUFFIX) }
            .filter(ConfigCheck::validName)
            .sortedWith(String.CASE_INSENSITIVE_ORDER)

    fun exists(name: String) = file(name).isFile

    fun read(name: String): String? = file(name).takeIf { it.isFile }?.readText()

    fun write(name: String, text: String) {
        require(ConfigCheck.validName(name)) { "Invalid tunnel name: $name" }
        val tmp = File(dir, ".$name$SUFFIX.tmp")
        FileOutputStream(tmp).use { out ->
            out.write(text.toByteArray())
            out.fd.sync()
        }
        if (!tmp.renameTo(file(name))) {
            tmp.delete()
            throw IOException("Could not save $name")
        }
    }

    fun rename(from: String, to: String) {
        require(ConfigCheck.validName(to)) { "Invalid tunnel name: $to" }
        if (!file(from).renameTo(file(to))) throw IOException("Could not rename $from to $to")
    }

    fun delete(name: String) {
        file(name).delete()
    }

    private fun file(name: String): File {
        require(ConfigCheck.validName(name)) { "Invalid tunnel name: $name" }
        return File(dir, name + SUFFIX)
    }

    companion object {
        const val SUFFIX = ".conf"
        const val MAX_CONFIG_BYTES = 64 * 1024
    }
}

class Prefs(context: Context) {
    private val sp = context.getSharedPreferences("burrow", Context.MODE_PRIVATE)

    /** The tunnel that was on when the app last left it; cleared when it is turned off. */
    var lastActive: String?
        get() = sp.getString("lastActive", null)
        set(value) = sp.edit().putString("lastActive", value).apply()

    var restoreOnBoot: Boolean
        get() = sp.getBoolean("restoreOnBoot", false)
        set(value) = sp.edit().putBoolean("restoreOnBoot", value).apply()
}
