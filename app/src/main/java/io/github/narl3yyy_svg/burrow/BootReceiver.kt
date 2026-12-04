package io.github.narl3yyy_svg.burrow

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Reconnects the tunnel that was on before a restart or an app update. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED && intent.action != Intent.ACTION_MY_PACKAGE_REPLACED) return
        val tunnels = BurrowApp.get(context).tunnels
        if (!tunnels.prefs.restoreOnBoot) return
        val pending = goAsync()
        tunnels.restore(fallbackToFirst = false).invokeOnCompletion { pending.finish() }
    }
}
