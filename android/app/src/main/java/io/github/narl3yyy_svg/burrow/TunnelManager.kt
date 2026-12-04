package io.github.narl3yyy_svg.burrow

import android.content.Context
import android.os.SystemClock
import android.util.Log
import com.wireguard.android.backend.BackendException
import com.wireguard.android.backend.GoBackend
import com.wireguard.android.backend.Tunnel
import java.util.concurrent.Executors
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

enum class Status { DOWN, CONNECTING, UP, DISCONNECTING }

data class TunnelItem(val name: String, val status: Status)

data class PeerStats(val publicKey: String, val rx: Long, val tx: Long, val latestHandshakeMillis: Long)

data class TunnelStats(
    val name: String,
    val rx: Long,
    val tx: Long,
    /** Wall-clock time of the newest handshake with any peer, 0 if none yet. */
    val latestHandshakeMillis: Long,
    /** SystemClock.elapsedRealtime() when the tunnel came up. */
    val upSinceElapsed: Long,
    val peers: List<PeerStats>,
)

/**
 * Brings tunnels up and down with the official WireGuard library's GoBackend
 * (wireguard-go inside Android's VpnService), one tunnel at a time, like the
 * desktop app. Every backend call runs on one background thread, in order, so
 * the interface never waits on the network and calls never overlap.
 */
class TunnelManager(context: Context, val store: TunnelStore, val prefs: Prefs) {
    private val backend = GoBackend(context.applicationContext)
    private val dispatcher = Executors.newSingleThreadExecutor { r -> Thread(r, "burrow-backend") }
        .asCoroutineDispatcher()
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)

    // Only touched on the backend thread. GoBackend tells tunnels apart by
    // identity, so each name keeps one Handle.
    private val handles = HashMap<String, Handle>()
    private val transitions = HashMap<String, Status>()
    private var upSince = 0L

    private val _items = MutableStateFlow<List<TunnelItem>>(emptyList())
    val items: StateFlow<List<TunnelItem>> = _items.asStateFlow()

    private val _errors = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val errors: SharedFlow<String> = _errors

    private inner class Handle(private val tunnelName: String) : Tunnel {
        override fun getName() = tunnelName

        // Also called when Android stops the VPN (another VPN app took over,
        // or the user revoked it in Settings).
        override fun onStateChange(newState: Tunnel.State) {
            scope.launch { publish() }
        }
    }

    init {
        scope.launch { publish() }
    }

    private fun handle(name: String) = handles.getOrPut(name) { Handle(name) }

    private fun running(): Set<String> =
        try {
            backend.runningTunnelNames
        } catch (e: Exception) {
            emptySet()
        }

    private fun publish() {
        val up = running()
        _items.value = store.names().map { name ->
            TunnelItem(name, transitions[name] ?: if (name in up) Status.UP else Status.DOWN)
        }
        handles.keys.retainAll { it in up || store.exists(it) }
    }

    fun refresh(): Job = scope.launch { publish() }

    /** Turn [name] on (switching off any other tunnel) or off. */
    fun setUp(name: String, up: Boolean): Job = scope.launch { applyState(name, up) }

    /** Bring back the tunnel that was on, e.g. after a reboot or for always-on VPN. */
    fun restore(fallbackToFirst: Boolean): Job = scope.launch {
        val name = prefs.lastActive?.takeIf { store.exists(it) }
            ?: (if (fallbackToFirst) store.names().firstOrNull() else null)
            ?: return@launch
        if (name !in running()) applyState(name, true)
    }

    private fun applyState(name: String, up: Boolean): Boolean {
        val wasUp = running()
        transitions[name] = if (up) Status.CONNECTING else Status.DISCONNECTING
        if (up) wasUp.filter { it != name }.forEach { transitions[it] = Status.DISCONNECTING }
        publish()
        return try {
            if (up) {
                val text = store.read(name) ?: throw ConfigProblem("There is no tunnel named $name.")
                val config = ConfigCheck.toBackendConfig(text)
                backend.setState(handle(name), Tunnel.State.UP, config)
                upSince = SystemClock.elapsedRealtime()
                prefs.lastActive = name
            } else {
                backend.setState(handle(name), Tunnel.State.DOWN, null)
                if (prefs.lastActive == name) prefs.lastActive = null
            }
            true
        } catch (e: Exception) {
            Log.w(TAG, "Could not turn $name ${if (up) "on" else "off"}", e)
            _errors.tryEmit(describe(name, e))
            false
        } finally {
            transitions.clear()
            publish()
        }
    }

    /**
     * Save a tunnel, renaming it from [oldName] if that differs. A tunnel that
     * is on is reconnected with the new config. Returns an error message, or
     * null when saved.
     */
    suspend fun save(oldName: String?, name: String, text: String): String? = withContext(dispatcher) {
        if (!ConfigCheck.validName(name)) {
            return@withContext "Names have 1–15 letters, digits or _ = + . - characters."
        }
        if (text.toByteArray().size > TunnelStore.MAX_CONFIG_BYTES) return@withContext "This config is too large."
        val parsed = ConfigCheck.parse(text)
        parsed.errors.firstOrNull()?.let { return@withContext it.toString() }
        if (name != oldName && store.exists(name)) return@withContext "A tunnel named $name already exists."
        val wasUp = oldName != null && oldName in running()
        try {
            if (oldName != null && oldName != name) {
                if (wasUp) backend.setState(handle(oldName), Tunnel.State.DOWN, null)
                store.write(oldName, text)
                store.rename(oldName, name)
                handles.remove(oldName)
                if (prefs.lastActive == oldName) prefs.lastActive = name
            } else {
                store.write(name, text)
            }
        } catch (e: Exception) {
            publish()
            return@withContext describe(name, e)
        }
        publish()
        if (wasUp && !applyState(name, true)) return@withContext "Saved, but $name could not reconnect."
        null
    }

    suspend fun delete(name: String) = withContext(dispatcher) {
        if (name in running()) {
            try {
                backend.setState(handle(name), Tunnel.State.DOWN, null)
            } catch (e: Exception) {
                Log.w(TAG, "Could not turn $name off", e)
            }
        }
        store.delete(name)
        handles.remove(name)
        if (prefs.lastActive == name) prefs.lastActive = null
        publish()
    }

    suspend fun read(name: String): String? = withContext(dispatcher) { store.read(name) }

    /**
     * Live statistics while collected (the screen showing them is started);
     * nothing is polled otherwise.
     */
    fun stats(name: String, periodMillis: Long = 1000): Flow<TunnelStats?> = flow {
        while (true) {
            emit(readStats(name))
            delay(periodMillis)
        }
    }.flowOn(dispatcher)

    private fun readStats(name: String): TunnelStats? {
        if (name !in running()) return null
        val s = try {
            backend.getStatistics(handle(name))
        } catch (e: Exception) {
            return null
        }
        val peers = s.peers().mapNotNull { key ->
            s.peer(key)?.let { PeerStats(key.toBase64(), it.rxBytes(), it.txBytes(), it.latestHandshakeEpochMillis()) }
        }
        return TunnelStats(
            name = name,
            rx = s.totalRx(),
            tx = s.totalTx(),
            latestHandshakeMillis = peers.maxOfOrNull { it.latestHandshakeMillis } ?: 0L,
            upSinceElapsed = upSince,
            peers = peers,
        )
    }

    private fun describe(name: String, e: Exception): String = when (e) {
        is ConfigProblem -> "$name: ${e.message}"
        is BackendException -> when (e.reason) {
            BackendException.Reason.VPN_NOT_AUTHORIZED -> "Burrow needs permission to set up a VPN."
            BackendException.Reason.DNS_RESOLUTION_FAILURE -> "Could not look up $name's endpoint. Check your connection."
            BackendException.Reason.TUN_CREATION_ERROR -> "Android could not create the VPN interface for $name."
            BackendException.Reason.UNABLE_TO_START_VPN -> "Android did not start the VPN service. Try again."
            else -> "Could not connect $name (${e.reason.name.lowercase().replace('_', ' ')})."
        }
        else -> "$name: ${e.message ?: e.javaClass.simpleName}"
    }

    companion object {
        private const val TAG = "Burrow"
    }
}
