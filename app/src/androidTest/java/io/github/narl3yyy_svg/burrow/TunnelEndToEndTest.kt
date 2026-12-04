package io.github.narl3yyy_svg.burrow

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/** Real tunnels to the CI job's WireGuard peer, through Android's VpnService. */
@RunWith(AndroidJUnit4::class)
class TunnelEndToEndTest {
    @Before
    fun setUp() {
        CiPeer.assumeAvailable()
        grantVpn()
        removeTunnels("e2e")
    }

    @After
    fun tearDown() {
        removeTunnels("e2e")
    }

    @Test
    fun splitTunnelCarriesTrafficAndStopsCleanly() {
        save("e2e-split", CiPeer.config(fullTunnel = false))
        assertNull("reachable without the tunnel?", httpGet("${CiPeer.SERVER}/ok", 2000))

        turn("e2e-split", true)
        waitFor("the probe server through the tunnel") { httpGet("${CiPeer.SERVER}/ok") == "burrow-ok" }
        assertEquals("10.99.0.2", httpGet("${CiPeer.SERVER}/ip"))
        waitFor("a handshake") { (firstStats("e2e-split")?.latestHandshakeMillis ?: 0L) > 0 }
        val stats = firstStats("e2e-split")!!
        assertTrue("no bytes counted: $stats", stats.rx > 0 && stats.tx > 0)
        assertEquals("e2e-split", tunnels.prefs.lastActive)

        // 1 MiB through the tunnel, intact.
        val big = httpGet("${CiPeer.SERVER}/bytes?n=1048576", 15000)
        assertEquals(1048576, big?.length)

        turn("e2e-split", false)
        assertNull("still reachable after turning it off", httpGet("${CiPeer.SERVER}/ok", 2000))
        assertNull(tunnels.prefs.lastActive)
    }

    @Test
    fun fullTunnelRoutesEverything() {
        save("e2e-full", CiPeer.config(fullTunnel = true))
        turn("e2e-full", true)
        waitFor("the probe server through the tunnel") { httpGet("${CiPeer.SERVER}/ip") == "10.99.0.2" }

        val cm = InstrumentationRegistry.getInstrumentation().targetContext
            .getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val caps = cm.getNetworkCapabilities(cm.activeNetwork)
        assertTrue("the default network isn't the VPN: $caps", caps?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true)

        // The internet, by name, through the tunnel (DNS too): the CI peer NATs it out.
        val before = firstStats("e2e-full")!!.rx
        waitFor("the internet through the tunnel", 30_000) {
            httpGet("http://connectivitycheck.gstatic.com/generate_204") != null
        }
        assertTrue(firstStats("e2e-full")!!.rx > before)
        turn("e2e-full", false)
    }

    @Test
    fun switchingTunnelsKeepsOnlyOneOn() {
        save("e2e-a", CiPeer.config(fullTunnel = false))
        save("e2e-b", CiPeer.config(fullTunnel = false, keepalive = 15))
        turn("e2e-a", true)
        turn("e2e-b", true)
        assertEquals(Status.DOWN, statusOf("e2e-a"))
        waitFor("traffic through e2e-b") { httpGet("${CiPeer.SERVER}/ok") == "burrow-ok" }
        turn("e2e-b", false)
    }

    @Test
    fun editingAndRenamingAnActiveTunnelReconnectsIt() {
        save("e2e-edit", CiPeer.config(fullTunnel = false))
        turn("e2e-edit", true)
        save("e2e-edit", CiPeer.config(fullTunnel = false, keepalive = 10), oldName = "e2e-edit")
        waitFor("e2e-edit back up") { statusOf("e2e-edit") == Status.UP }
        waitFor("traffic after the edit") { httpGet("${CiPeer.SERVER}/ok") == "burrow-ok" }

        save("e2e-renamed", CiPeer.config(fullTunnel = false), oldName = "e2e-edit")
        waitFor("e2e-renamed up") { statusOf("e2e-renamed") == Status.UP }
        assertNull(statusOf("e2e-edit"))
        assertEquals("e2e-renamed", tunnels.prefs.lastActive)
        waitFor("traffic after the rename") { httpGet("${CiPeer.SERVER}/ok") == "burrow-ok" }

        kotlinx.coroutines.runBlocking { tunnels.delete("e2e-renamed") }
        waitFor("the deleted tunnel to stop") { httpGet("${CiPeer.SERVER}/ok", 1500) == null }
    }

    @Test
    fun manyOnOffCyclesLeakNothing() {
        save("e2e-cycle", CiPeer.config(fullTunnel = false))
        fun cycles(n: Int, from: Int) = repeat(n) { k ->
            val i = from + k
            turn("e2e-cycle", true)
            if (i % 5 == 0) waitFor("traffic in cycle $i") { httpGet("${CiPeer.SERVER}/ok") == "burrow-ok" }
            turn("e2e-cycle", false)
        }
        fun settled(): Sample {
            System.gc(); Runtime.getRuntime().gc(); Thread.sleep(2000)
            return sample()
        }
        // Thread pools (binder, the Go runtime, coroutines) grow to a ceiling
        // while warming up; a leak keeps growing. Compare the second half.
        cycles(20, 0)
        val start = settled()
        log("cycles: after warm-up $start threads=${threadNames()}")
        cycles(20, 20)
        val mid = settled()
        cycles(20, 40)
        val end = settled()
        log("cycles: mid=$mid end=$end threads=${threadNames()}")
        assertTrue("threads keep growing: $start -> $mid -> $end ${threadNames()}", end.threads - mid.threads <= 3 && end.threads - start.threads <= 8)
        assertTrue("file descriptors grew: $start -> $mid -> $end", end.fds - start.fds <= 8)
        assertTrue("memory grew ${(end.pssKb - start.pssKb) / 1024} MiB: $start -> $end", end.pssKb - start.pssKb < 16 * 1024)
    }

    @Test
    fun badConfigReportsAnErrorAndStaysOff() {
        save("e2e-bad", CiPeer.config(fullTunnel = false))
        // Break it behind the manager's back, like a damaged file.
        tunnels.store.write("e2e-bad", "[Interface]\nPrivateKey = nope\n")
        kotlinx.coroutines.runBlocking { tunnels.setUp("e2e-bad", true).join() }
        assertEquals(Status.DOWN, statusOf("e2e-bad"))
    }
}
