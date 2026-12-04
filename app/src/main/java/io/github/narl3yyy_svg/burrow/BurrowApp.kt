package io.github.narl3yyy_svg.burrow

import android.app.Application
import android.content.Context
import com.wireguard.android.backend.GoBackend
import java.io.File

class BurrowApp : Application() {
    lateinit var tunnels: TunnelManager
        private set

    override fun onCreate() {
        super.onCreate()
        tunnels = TunnelManager(this, TunnelStore(File(filesDir, "tunnels")), Prefs(this))
        // Always-on VPN (Settings → Network → VPN): Android starts the VPN
        // service by itself, and Burrow brings up the last tunnel.
        GoBackend.setAlwaysOnCallback { tunnels.restore(fallbackToFirst = true) }
    }

    companion object {
        fun get(context: Context) = context.applicationContext as BurrowApp
    }
}
