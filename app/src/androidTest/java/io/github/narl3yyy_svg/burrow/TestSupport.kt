package io.github.narl3yyy_svg.burrow

import android.os.Debug
import android.os.SystemClock
import android.util.Log
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URL
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Assume.assumeTrue

/**
 * The WireGuard peer the CI job runs next to the emulator (android/ci/peer-up.sh):
 * the kernel's wg0 at 10.99.0.1, reached at 10.0.2.2:51820 (the host as seen
 * from the emulator), with an HTTP server on 10.99.0.1:8080 that only answers
 * through the tunnel. Its keys arrive as instrumentation arguments.
 */
object CiPeer {
    private val args get() = InstrumentationRegistry.getArguments()
    val serverPublicKey: String? get() = args.getString("peerPublicKey")
    val clientPrivateKey: String? get() = args.getString("clientPrivateKey")
    val endpoint: String get() = args.getString("peerEndpoint") ?: "10.0.2.2:51820"
    const val SERVER = "http://10.99.0.1:8080"

    /** Skips the test without a peer, unless -e requirePeer true (CI) makes that a failure. */
    fun assumeAvailable() {
        val have = serverPublicKey != null && clientPrivateKey != null
        if (args.getString("requirePeer") == "true") assertTrue("No CI WireGuard peer arguments", have)
        assumeTrue("No CI WireGuard peer (pass -e peerPublicKey and -e clientPrivateKey)", have)
    }

    fun config(fullTunnel: Boolean, keepalive: Int = 25) = buildString {
        append("[Interface]\nPrivateKey = $clientPrivateKey\nAddress = 10.99.0.2/32\n")
        if (fullTunnel) append("DNS = 1.1.1.1\n")
        append("\n[Peer]\nPublicKey = $serverPublicKey\n")
        append("AllowedIPs = ").append(if (fullTunnel) "0.0.0.0/0, ::/0" else "10.99.0.0/24").append('\n')
        append("Endpoint = $endpoint\nPersistentKeepalive = $keepalive\n")
    }
}

val app: BurrowApp get() = BurrowApp.get(InstrumentationRegistry.getInstrumentation().targetContext)
val tunnels: TunnelManager get() = app.tunnels

fun shell(cmd: String): String {
    val pfd = InstrumentationRegistry.getInstrumentation().uiAutomation.executeShellCommand(cmd)
    return android.os.ParcelFileDescriptor.AutoCloseInputStream(pfd).use { it.readBytes().toString(Charsets.UTF_8) }
}

fun grantVpn() {
    shell("appops set ${app.packageName} ACTIVATE_VPN allow")
}

/** Remove every tunnel whose name starts with [prefix]. */
fun removeTunnels(prefix: String) = runBlocking {
    tunnels.store.names().filter { it.startsWith(prefix) }.forEach { tunnels.delete(it) }
}

fun waitFor(what: String, timeoutMs: Long = 20_000, check: () -> Boolean) {
    val end = SystemClock.elapsedRealtime() + timeoutMs
    while (SystemClock.elapsedRealtime() < end) {
        if (check()) return
        Thread.sleep(200)
    }
    fail("Timed out waiting for $what")
}

fun statusOf(name: String) = tunnels.items.value.firstOrNull { it.name == name }?.status

fun turn(name: String, on: Boolean) {
    runBlocking { tunnels.setUp(name, on).join() }
    waitFor("$name to be ${if (on) "up" else "down"}") { statusOf(name) == if (on) Status.UP else Status.DOWN }
}

fun save(name: String, text: String, oldName: String? = null) {
    val error = runBlocking { tunnels.save(oldName, name, text) }
    if (error != null) fail("Could not save $name: $error")
}

/**
 * Body of a GET, or null when it fails (timeouts are short on purpose).
 * A plain socket, not HttpURLConnection: that one keeps an OkHttp connection
 * pool (and its thread) per network, which would hide or fake a thread leak.
 */
fun httpGet(url: String, timeoutMs: Int = 4000): String? = try {
    val u = URL(url)
    val port = if (u.port > 0) u.port else 80
    val path = (u.path.ifEmpty { "/" }) + (u.query?.let { "?$it" } ?: "")
    Socket().use { sock ->
        sock.connect(InetSocketAddress(u.host, port), timeoutMs)
        sock.soTimeout = timeoutMs
        sock.getOutputStream().write("GET $path HTTP/1.0\r\nHost: ${u.host}\r\nConnection: close\r\n\r\n".toByteArray())
        val raw = sock.getInputStream().readBytes().toString(Charsets.ISO_8859_1)
        val split = raw.indexOf("\r\n\r\n")
        val status = raw.substringBefore("\r\n").split(' ').getOrNull(1)?.toIntOrNull()
        if (split >= 0 && status != null && status in 200..299) raw.substring(split + 4) else null
    }
} catch (e: Exception) {
    null
}

fun firstStats(name: String): TunnelStats? = runBlocking { tunnels.stats(name).first() }

data class Sample(val pssKb: Int, val threads: Int, val fds: Int)

fun sample(): Sample {
    val threads = File("/proc/self/status").readLines()
        .firstOrNull { it.startsWith("Threads:") }?.substringAfter(':')?.trim()?.toInt() ?: -1
    val fds = File("/proc/self/fd").list()?.size ?: -1
    return Sample((Debug.getPss()).toInt(), threads, fds)
}

/** This process's threads by name ("binder" x 15, ...), to see what grew. */
fun threadNames(): Map<String, Int> =
    (File("/proc/self/task").listFiles() ?: emptyArray())
        .mapNotNull { runCatching { File(it, "comm").readText().trim() }.getOrNull() }
        .groupingBy { it.replace(Regex("[\\d:_-]+$"), "").ifEmpty { "?" } }
        .eachCount().toSortedMap()

fun log(msg: String) {
    Log.i("BurrowTest", msg)
    println("BurrowTest: $msg")
}
