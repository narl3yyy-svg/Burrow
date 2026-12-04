package io.github.narl3yyy_svg.burrow

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The same cases as the desktop app's tests/test_config.py. */
class ConfigCheckTest {
    private val priv = Keys.generatePrivateKey()
    private val peer = Keys.publicKey(Keys.generatePrivateKey())!!
    private val psk = Keys.generatePrivateKey()

    private val full = """
        # exported from a VPN provider
        [Interface]
        PrivateKey = $priv
        Address = 10.8.0.2/24, fd00::2/64
        DNS = 10.8.0.1, 2606:4700:4700::1111, corp.example
        MTU = 1420
        ListenPort = 51820
        PostUp = iptables -A FORWARD -i %i -j ACCEPT

        [Peer]
        PublicKey = $peer
        PresharedKey = $psk
        AllowedIPs = 0.0.0.0/0, ::/0
        Endpoint = vpn.example.com:51820
        PersistentKeepalive = 25
    """.trimIndent() + "\n"

    @Test
    fun fullConfig() {
        val cfg = ConfigCheck.parse(full)
        assertTrue(cfg.issues.toString(), cfg.ok)
        assertEquals(listOf("10.8.0.2/24", "fd00::2/64"), cfg.addresses)
        assertEquals(listOf("10.8.0.1", "2606:4700:4700::1111", "corp.example"), cfg.dns)
        assertEquals(1420, cfg.mtu)
        assertEquals(51820, cfg.listenPort)
        assertEquals(1, cfg.peers.size)
        val p = cfg.peers[0]
        assertEquals(peer, p.publicKey)
        assertEquals(psk, p.presharedKey)
        assertEquals(25, p.persistentKeepalive)
        assertTrue(cfg.routesAllIpv4 && cfg.routesAllIpv6 && cfg.fullTunnel)
        assertEquals(Keys.publicKey(priv), cfg.publicKey)
        assertEquals(1, cfg.warnings.size)
        assertTrue(cfg.warnings[0].message.contains("PostUp"))
    }

    @Test
    fun backendTextDropsWgQuickHooksAndParsesAgain() {
        val out = ConfigCheck.parse(full).toBackendText()
        assertFalse(out.contains("PostUp"))
        assertTrue(out.contains("AllowedIPs = 0.0.0.0/0, ::/0"))
        val again = ConfigCheck.parse(out)
        assertTrue(again.ok)
        assertEquals("vpn.example.com:51820", again.peers[0].endpoint)
    }

    @Test
    fun keysAndSectionsAreCaseInsensitive() {
        val cfg = ConfigCheck.parse("[interface]\nprivatekey=$priv\naddress=10.0.0.2/32\n[PEER]\npublickey=$peer\n")
        assertTrue(cfg.issues.toString(), cfg.ok)
    }

    @Test
    fun splitTunnel() {
        val cfg = ConfigCheck.parse("[Interface]\nPrivateKey=$priv\nAddress=10.0.0.2/32\n[Peer]\nPublicKey=$peer\nAllowedIPs=10.0.0.0/24\n")
        assertFalse(cfg.fullTunnel)
    }

    @Test
    fun templateIsValid() {
        val cfg = ConfigCheck.parse(ConfigCheck.template())
        assertTrue(cfg.ok)
        assertTrue(cfg.warnings.isNotEmpty())
    }

    @Test
    fun androidAppLists() {
        val base = "[Interface]\nPrivateKey = $priv\n"
        val ok = ConfigCheck.parse(base + "ExcludedApplications = com.example.bank, org.example.tv\n")
        assertTrue(ok.issues.toString(), ok.ok)
        assertEquals(listOf("com.example.bank", "org.example.tv"), ok.excludedApps)
        assertTrue(ok.toBackendText().contains("ExcludedApplications = com.example.bank, org.example.tv"))
        assertError(base + "IncludedApplications = a.b\nExcludedApplications = c.d\n", "not both")
        assertError(base + "ExcludedApplications = not a package\n", "package name")
    }

    @Test
    fun fwMarkIsAcceptedButIgnored() {
        val cfg = ConfigCheck.parse("[Interface]\nPrivateKey = $priv\nFwMark = 0x1234\n")
        assertTrue(cfg.ok)
        assertTrue(cfg.warnings.any { it.message.contains("FwMark") })
        assertFalse(cfg.toBackendText().contains("FwMark"))
    }

    private fun assertError(text: String, fragment: String, line: Int? = null) {
        val cfg = ConfigCheck.parse(text)
        assertFalse("expected an error for:\n$text", cfg.ok)
        val msgs = cfg.errors.joinToString(" | ")
        assertTrue("“$fragment” not in: $msgs", msgs.contains(fragment))
        if (line != null) assertEquals(line, cfg.errors[0].line)
    }

    @Test
    fun errors() {
        val base = "[Interface]\nPrivateKey = $priv\n"
        assertError("", "[Interface] section is required")
        assertError("[Interface]\nAddress = 10.0.0.1/24\n", "needs a PrivateKey")
        assertError("[Interface]\nPrivateKey = nope\n", "not a valid WireGuard key", 2)
        assertError(base + "Address = 10.0.0.300/24\n", "not a valid address", 3)
        assertError(base + "ListenPort = 70000\n", "ListenPort")
        assertError(base + "MTU = 100\n", "MTU")
        assertError(base + "Bogus = 1\n", "Unknown [Interface] option")
        assertError(base + "PrivateKey = $priv\n", "more than once")
        assertError(base + "[Peer]\nAllowedIPs = 0.0.0.0/0\n", "needs a PublicKey")
        assertError(base + "[Peer]\nPublicKey = $peer\nEndpoint = nohost\n", "Endpoint")
        assertError(base + "[Peer]\nPublicKey = $peer\nAllowedIPs = 10.0.0.0/33\n", "valid IP range")
        assertError(base + "[Peer]\nPublicKey = $peer\n[Peer]\nPublicKey = $peer\n", "same PublicKey")
        assertError(base + "[Peer]\nPublicKey = ${Keys.publicKey(priv)}\n", "own public key")
        assertError(base + "[Interface]\n", "Only one [Interface]")
        assertError(base + "[Wat]\n", "Unknown section")
        assertError("PrivateKey = x\n", "must be inside")
        assertError(base + "garbage line\n", "Key = Value")
        assertError(base + "FwMark = 0x1FFFFFFFF\n", "FwMark")
        assertError(base + "FwMark = 99999999999\n", "FwMark")
    }

    @Test
    fun endpoints() {
        val good = listOf("1.2.3.4:51820", "vpn.example.com:1", "[2001:db8::1]:51820", "host:65535")
        val bad = listOf(
            "1.2.3.4", "2001:db8::1:51820", "[2001:db8::1]", "host:0", "host:65536",
            ":51820", "-bad-.com:1", "[1.2.3.4]:5",
        )
        good.forEach { assertTrue(it, ConfigCheck.validEndpoint(it)) }
        bad.forEach { assertFalse(it, ConfigCheck.validEndpoint(it)) }
    }

    @Test
    fun names() {
        listOf("wg0", "home", "work-vpn", "a.b_c=d+e", "x".repeat(15)).forEach { assertTrue(it, ConfigCheck.validName(it)) }
        listOf("", "x".repeat(16), "has space", "slash/x", "..", ".", "émoji").forEach { assertFalse(it, ConfigCheck.validName(it)) }
    }

    @Test
    fun namesFromFiles() {
        assertEquals("My_VPN_2", ConfigCheck.nameFromFile("My VPN (2).conf"))
        assertEquals("se-sto-wg-001", ConfigCheck.nameFromFile("se-sto-wg-001.conf"))
        assertEquals("averyveryverylo", ConfigCheck.nameFromFile("averyveryverylongname.conf"))
        assertEquals("tunnel", ConfigCheck.nameFromFile("((((.conf"))
    }

    @Test
    fun ipLiterals() {
        listOf("0.0.0.0", "255.255.255.255", "10.0.0.1").forEach { assertTrue(it, Net.isIPv4(it)) }
        listOf("256.0.0.1", "1.2.3", "01.2.3.4", "1.2.3.4.5", "a.b.c.d", "").forEach { assertFalse(it, Net.isIPv4(it)) }
        listOf("::", "::1", "fd00::2", "2001:db8:0:0:0:0:0:1", "::ffff:10.0.0.1", "1::").forEach { assertTrue(it, Net.isIPv6(it)) }
        listOf(":::", "1:2:3:4:5:6:7:8:9", "1::2::3", "12345::", "g::1", "1.2.3.4").forEach { assertFalse(it, Net.isIPv6(it)) }
        assertEquals(4, Net.version("10.0.0.0/8"))
        assertEquals(6, Net.version("::/0"))
        assertEquals(null, Net.version("10.0.0.0/33"))
        assertTrue(Net.isDefault("0.0.0.0/0", 4))
        assertFalse(Net.isDefault("0.0.0.0/1", 4))
    }

    @Test
    fun keys() {
        assertTrue(Keys.isValid(priv))
        assertFalse(Keys.isValid("short="))
        assertFalse(Keys.isValid("!".repeat(43) + "="))
        // RFC 7748 test vector (Alice).
        val alicePriv = java.util.Base64.getEncoder().encodeToString(
            hex("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a"),
        )
        val alicePub = java.util.Base64.getEncoder().encodeToString(
            hex("8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a"),
        )
        assertEquals(alicePub, Keys.publicKey(alicePriv))
    }

    private fun hex(s: String) = ByteArray(s.length / 2) { s.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
}
