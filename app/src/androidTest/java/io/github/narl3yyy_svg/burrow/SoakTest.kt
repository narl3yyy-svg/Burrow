package io.github.narl3yyy_svg.burrow

import android.content.Intent
import android.os.SystemClock
import androidx.lifecycle.Lifecycle
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.After
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/**
 * A tunnel left on for a long time, the way a phone uses it: probed every few
 * seconds, the app's screen shown and hidden, the tunnel switched off and on,
 * and the device sent into Doze. Memory, threads and file descriptors are
 * sampled every minute and must stay flat.
 *
 *   -e soakMinutes 60   how long (default 3)
 */
@RunWith(AndroidJUnit4::class)
class SoakTest {
    private val name = "soak"

    @Before
    fun setUp() {
        CiPeer.assumeAvailable()
        grantVpn()
        removeTunnels(name)
    }

    @After
    fun tearDown() {
        shell("dumpsys deviceidle unforce")
        shell("dumpsys battery reset")
        removeTunnels(name)
    }

    @Test
    fun tunnelStaysUpAndStableForALongTime() {
        val minutes = InstrumentationRegistry.getArguments().getString("soakMinutes")?.toIntOrNull() ?: 3
        save(name, CiPeer.config(fullTunnel = false))
        turn(name, true)
        waitFor("first traffic") { httpGet("${CiPeer.SERVER}/ok") == "burrow-ok" }

        // The detail screen polls live statistics while it is shown.
        val intent = Intent(InstrumentationRegistry.getInstrumentation().targetContext, MainActivity::class.java)
            .putExtra(MainActivity.EXTRA_TUNNEL, name)
        val scenario = ActivityScenario.launch<MainActivity>(intent)

        val start = SystemClock.elapsedRealtime()
        val end = start + minutes * 60_000L
        var nextProbe = start
        var nextSample = start
        var minute = 0
        var ok = 0
        var failed = 0
        var excused = 0 // probes during Doze or a planned reconnect, not counted
        var excuseUntil = 0L
        var dozeUntil = 0L
        var dozeAt = if (minutes >= 20) start + 10 * 60_000L else Long.MAX_VALUE
        var dozeLeft = if (minutes >= 20) 1 + (minutes - 20) / 30 else 0
        val samples = ArrayList<Sample>()
        val failures = ArrayList<String>()

        while (SystemClock.elapsedRealtime() < end) {
            val now = SystemClock.elapsedRealtime()
            if (now >= nextProbe) {
                nextProbe += 5_000
                val body = httpGet("${CiPeer.SERVER}/ok")
                when {
                    now < excuseUntil || now < dozeUntil -> excused++
                    body == "burrow-ok" -> ok++
                    else -> {
                        failed++
                        failures.add("minute $minute: probe failed")
                    }
                }
            }
            if (now >= nextSample) {
                nextSample += 60_000
                val s = sample()
                samples.add(s)
                val st = firstStats(name)
                val hsAge = st?.latestHandshakeMillis?.takeIf { it > 0 }?.let { (System.currentTimeMillis() - it) / 1000 }
                log(
                    "soak minute=$minute pss=${s.pssKb / 1024}MiB threads=${s.threads} fds=${s.fds} " +
                        "ok=$ok failed=$failed excused=$excused rx=${st?.rx} tx=${st?.tx} handshake_age_s=$hsAge",
                )
                when {
                    // Every 7 minutes the app goes to the background for a minute, then comes back.
                    minute > 0 && minute % 7 == 0 -> scenario.moveToState(Lifecycle.State.CREATED)
                    minute > 0 && minute % 7 == 1 -> scenario.moveToState(Lifecycle.State.RESUMED)
                }
                // Every 15 minutes the tunnel is switched off and on again.
                if (minute > 0 && minute % 15 == 0) {
                    excuseUntil = SystemClock.elapsedRealtime() + 20_000
                    turn(name, false)
                    turn(name, true)
                }
                minute++
            }
            if (dozeLeft > 0 && now >= dozeAt) {
                log("soak: entering Doze for 5 minutes")
                shell("dumpsys battery unplug")
                log("soak: " + shell("dumpsys deviceidle force-idle").trim())
                dozeUntil = now + 5 * 60_000L
                dozeAt = now + 30 * 60_000L
                dozeLeft--
            }
            if (dozeUntil in 1..now) {
                log("soak: leaving Doze")
                shell("dumpsys deviceidle unforce")
                shell("dumpsys battery reset")
                dozeUntil = 0
                // The tunnel must carry traffic again within a minute, by itself.
                val back = SystemClock.elapsedRealtime()
                waitFor("traffic after Doze", 60_000) { httpGet("${CiPeer.SERVER}/ok") == "burrow-ok" }
                log("soak: traffic back ${(SystemClock.elapsedRealtime() - back) / 1000} s after Doze")
                excuseUntil = 0
            }
            Thread.sleep(250)
        }
        scenario.close()

        val st = firstStats(name)
        log("soak done: minutes=$minutes ok=$ok failed=$failed excused=$excused samples=$samples")
        assertTrue("tunnel is not up at the end", statusOf(name) == Status.UP)
        assertTrue("no handshake in the last 3 minutes", st != null && System.currentTimeMillis() - st.latestHandshakeMillis < 180_000)
        val total = ok + failed
        assertTrue("$failed of $total probes failed: $failures", failed * 100 <= total) // ≥ 99 %

        // Flat resource use: compare the last third against minutes 2–4 (after warm-up).
        if (samples.size >= 6) {
            val base = samples.subList(2, 5)
            val tail = samples.subList(samples.size * 2 / 3, samples.size)
            val basePss = base.map { it.pssKb }.sorted()[1]
            val growth = tail.maxOf { it.pssKb } - basePss
            assertTrue("memory grew ${growth / 1024} MiB: $samples", growth < 32 * 1024)
            assertTrue("threads grew: $samples", tail.maxOf { it.threads } - base.maxOf { it.threads } <= 8)
            assertTrue("file descriptors grew: $samples", tail.maxOf { it.fds } - base.maxOf { it.fds } <= 12)
        }
        turn(name, false)
    }
}
