package io.github.narl3yyy_svg.burrow

import com.wireguard.config.BadConfigException
import com.wireguard.config.Config
import com.wireguard.crypto.Key
import com.wireguard.crypto.KeyFormatException
import com.wireguard.crypto.KeyPair
import java.io.ByteArrayInputStream
import java.io.IOException
import java.util.Base64

/**
 * Parsing and validation of WireGuard `.conf` text, with the same rules and
 * messages as the desktop app (burrow/config.py). The text the user typed is
 * kept as the source of truth; [ParsedConfig.toBackendText] produces the clean
 * config that is handed to the WireGuard backend.
 */
data class Issue(val line: Int, val message: String, val warning: Boolean = false) {
    override fun toString() = if (line > 0) "Line $line: $message" else message
}

class Peer {
    var publicKey = ""
    var presharedKey = ""
    val allowedIps = mutableListOf<String>()
    var endpoint = ""
    var persistentKeepalive = 0
}

class ParsedConfig {
    var privateKey = ""
    val addresses = mutableListOf<String>()
    val dns = mutableListOf<String>()
    var listenPort: Int? = null
    var mtu: Int? = null
    val includedApps = mutableListOf<String>()
    val excludedApps = mutableListOf<String>()
    val peers = mutableListOf<Peer>()
    val issues = mutableListOf<Issue>()

    val errors: List<Issue> get() = issues.filter { !it.warning }
    val warnings: List<Issue> get() = issues.filter { it.warning }
    val ok: Boolean get() = issues.none { !it.warning }

    val publicKey: String get() = Keys.publicKey(privateKey) ?: ""
    val routesAllIpv4: Boolean get() = peers.any { p -> p.allowedIps.any { Net.isDefault(it, 4) } }
    val routesAllIpv6: Boolean get() = peers.any { p -> p.allowedIps.any { Net.isDefault(it, 6) } }
    val fullTunnel: Boolean get() = routesAllIpv4 || routesAllIpv6

    /** Only the options the WireGuard backend understands. */
    fun toBackendText(): String = buildString {
        append("[Interface]\nPrivateKey = ").append(privateKey).append('\n')
        if (addresses.isNotEmpty()) append("Address = ").append(addresses.joinToString(", ")).append('\n')
        if (dns.isNotEmpty()) append("DNS = ").append(dns.joinToString(", ")).append('\n')
        listenPort?.let { append("ListenPort = ").append(it).append('\n') }
        mtu?.let { append("MTU = ").append(it).append('\n') }
        if (includedApps.isNotEmpty()) append("IncludedApplications = ").append(includedApps.joinToString(", ")).append('\n')
        if (excludedApps.isNotEmpty()) append("ExcludedApplications = ").append(excludedApps.joinToString(", ")).append('\n')
        for (p in peers) {
            append("\n[Peer]\nPublicKey = ").append(p.publicKey).append('\n')
            if (p.presharedKey.isNotEmpty()) append("PresharedKey = ").append(p.presharedKey).append('\n')
            if (p.allowedIps.isNotEmpty()) append("AllowedIPs = ").append(p.allowedIps.joinToString(", ")).append('\n')
            if (p.endpoint.isNotEmpty()) append("Endpoint = ").append(p.endpoint).append('\n')
            if (p.persistentKeepalive > 0) append("PersistentKeepalive = ").append(p.persistentKeepalive).append('\n')
        }
    }
}

class ConfigProblem(message: String) : Exception(message)

object Keys {
    fun decode(text: String): ByteArray? {
        val t = text.trim()
        if (t.length != 44 || !t.endsWith("=")) return null
        return try {
            Base64.getDecoder().decode(t).takeIf { it.size == 32 }
        } catch (e: IllegalArgumentException) {
            null
        }
    }

    fun isValid(text: String) = decode(text) != null

    fun publicKey(privateKey: String): String? {
        if (!isValid(privateKey)) return null
        return try {
            KeyPair(Key.fromBase64(privateKey.trim())).publicKey.toBase64()
        } catch (e: KeyFormatException) {
            null
        }
    }

    fun generatePrivateKey(): String = KeyPair().privateKey.toBase64()
}

/** IP literal checks that never touch DNS (InetAddress would resolve names). */
object Net {
    private fun isDigits(s: String) = s.isNotEmpty() && s.all { it in '0'..'9' }
    private fun isHex(c: Char) = c in '0'..'9' || c in 'a'..'f' || c in 'A'..'F'

    fun isIPv4(s: String): Boolean {
        val parts = s.split('.')
        return parts.size == 4 && parts.all { p ->
            isDigits(p) && p.length <= 3 && (p.length == 1 || p[0] != '0') && p.toInt() <= 255
        }
    }

    fun isIPv6(s: String): Boolean {
        val lastColon = s.lastIndexOf(':')
        if (lastColon < 0) return false
        var text = s
        val tail = s.substring(lastColon + 1)
        if ('.' in tail) {
            if (!isIPv4(tail)) return false
            text = s.substring(0, lastColon + 1) + "0:0" // an embedded IPv4 address is two groups
        }
        fun groups(part: String): Int? {
            if (part.isEmpty()) return 0
            val gs = part.split(':')
            return if (gs.all { g -> g.isNotEmpty() && g.length <= 4 && g.all(::isHex) }) gs.size else null
        }
        val gap = text.indexOf("::")
        if (gap < 0) return groups(text) == 8
        if (text.indexOf("::", gap + 1) >= 0) return false
        val before = groups(text.substring(0, gap)) ?: return false
        val after = groups(text.substring(gap + 2)) ?: return false
        return before + after <= 7
    }

    fun isIp(s: String) = isIPv4(s) || isIPv6(s)

    /** "address[/prefix]", like Python's ip_interface / ip_network(strict=False). */
    fun version(cidr: String): Int? {
        val slash = cidr.indexOf('/')
        val ip = if (slash < 0) cidr else cidr.substring(0, slash)
        val v = when {
            isIPv4(ip) -> 4
            isIPv6(ip) -> 6
            else -> return null
        }
        if (slash >= 0) {
            val prefix = cidr.substring(slash + 1)
            if (!isDigits(prefix) || prefix.length > 3 || prefix.toInt() > (if (v == 4) 32 else 128)) return null
        }
        return v
    }

    fun isDefault(cidr: String, v: Int): Boolean {
        val slash = cidr.indexOf('/')
        return slash >= 0 && version(cidr) == v && cidr.substring(slash + 1).toInt() == 0
    }
}

object ConfigCheck {
    // Same rule as the official WireGuard apps: the tunnel name is the interface name.
    private val NAME_RE = Regex("^[A-Za-z0-9_=+.-]{1,15}$")
    private val HOST_RE =
        Regex("^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*\\.?$")
    private val PACKAGE_RE = Regex("^[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z][A-Za-z0-9_]*)+$")

    // wg-quick options the backend cannot apply: accepted (so files exported
    // from other tools import cleanly) but reported and left out.
    private val IGNORED_INTERFACE_KEYS = setOf("preup", "postup", "predown", "postdown", "saveconfig", "table")
    private val REPEATABLE = setOf("address", "dns", "allowedips", "includedapplications", "excludedapplications")

    fun validName(name: String) = NAME_RE.matches(name) && name != "." && name != ".."

    /** A valid tunnel name made from a file name ("My VPN (2).conf" -> "My_VPN_2"). */
    fun nameFromFile(fileName: String): String {
        val base = fileName.substringAfterLast('/').removeSuffix(".conf").removeSuffix(".CONF")
        val cleaned = base.map { if (it.isLetterOrDigit() && it.code < 128 || it in "_=+.-") it else '_' }
            .joinToString("").replace(Regex("_+"), "_").trim('_', '.').take(15).trimEnd('.')
        return if (validName(cleaned)) cleaned else "tunnel"
    }

    fun validEndpoint(value: String): Boolean {
        val host: String
        val port: String
        if (value.startsWith("[")) {
            val close = value.indexOf("]:")
            if (close < 0) return false
            host = value.substring(1, close)
            port = value.substring(close + 2)
            if (!Net.isIPv6(host)) return false
        } else {
            val colon = value.lastIndexOf(':')
            if (colon < 0) return false
            host = value.substring(0, colon)
            port = value.substring(colon + 1)
            if (host.isEmpty() || ':' in host) return false
            if (!(Net.isIPv4(host) || HOST_RE.matches(host))) return false
        }
        val p = if (port.isNotEmpty() && port.length <= 5 && port.all { it in '0'..'9' }) port.toInt() else -1
        return p in 1..65535
    }

    fun template(privateKey: String = Keys.generatePrivateKey()) = "[Interface]\nPrivateKey = $privateKey\n"

    private fun splitList(value: String) = value.split(',').map { it.trim() }.filter { it.isNotEmpty() }
    private fun smallNumber(value: String, max: Int): Int? =
        if (value.isNotEmpty() && value.length <= 6 && value.all { it in '0'..'9' }) value.toInt().takeIf { it <= max } else null

    /** Parse a config. Problems are collected in [ParsedConfig.issues]; never throws. */
    fun parse(text: String): ParsedConfig {
        val cfg = ParsedConfig()
        val issues = cfg.issues
        fun err(n: Int, msg: String) = issues.add(Issue(n, msg))
        fun warn(n: Int, msg: String) = issues.add(Issue(n, msg, warning = true))

        var section: String? = null
        var peer: Peer? = null
        var seen = HashSet<String>()
        var interfaceLine = 0
        val peerLines = mutableListOf<Int>()

        text.lines().forEachIndexed { i, raw ->
            val n = i + 1
            val line = raw.substringBefore('#').trim()
            if (line.isEmpty()) return@forEachIndexed
            if (line.startsWith("[") && line.endsWith("]")) {
                when (line.substring(1, line.length - 1).trim().lowercase()) {
                    "interface" -> {
                        if (interfaceLine != 0) err(n, "Only one [Interface] section is allowed.")
                        if (interfaceLine == 0) interfaceLine = n
                        section = "interface"; peer = null
                    }
                    "peer" -> {
                        peer = Peer().also { cfg.peers.add(it) }
                        peerLines.add(n)
                        section = "peer"
                    }
                    else -> {
                        err(n, "Unknown section [${line.substring(1, line.length - 1).trim()}].")
                        section = null; peer = null
                    }
                }
                seen = HashSet()
                return@forEachIndexed
            }
            val eq = line.indexOf('=')
            val key = if (eq < 0) line else line.substring(0, eq).trim()
            val value = if (eq < 0) "" else line.substring(eq + 1).trim()
            val lkey = key.lowercase()
            if (eq < 0 || key.isEmpty()) {
                err(n, "Expected “Key = Value”, found “$line”.")
                return@forEachIndexed
            }
            if (section == null) {
                err(n, "“$key” must be inside an [Interface] or [Peer] section.")
                return@forEachIndexed
            }
            if (lkey in seen && lkey !in REPEATABLE) {
                err(n, "“$key” is set more than once in this section.")
                return@forEachIndexed
            }
            seen.add(lkey)
            if (section == "interface") interfaceKey(cfg, n, key, lkey, value, ::err, ::warn)
            else peerKey(peer!!, n, key, lkey, value, ::err)
        }

        if (interfaceLine == 0) err(0, "An [Interface] section is required.")
        else if (cfg.privateKey.isEmpty()) err(interfaceLine, "[Interface] needs a PrivateKey.")

        if (cfg.includedApps.isNotEmpty() && cfg.excludedApps.isNotEmpty()) {
            err(interfaceLine, "Use IncludedApplications or ExcludedApplications, not both.")
        }

        val ownKey = cfg.publicKey
        val seenKeys = HashSet<String>()
        peerLines.zip(cfg.peers).forEach { (lineNo, p) ->
            when {
                p.publicKey.isEmpty() -> err(lineNo, "Each [Peer] needs a PublicKey.")
                !seenKeys.add(p.publicKey) -> err(lineNo, "Two peers have the same PublicKey.")
            }
            if (p.publicKey.isNotEmpty() && p.publicKey == ownKey) {
                err(lineNo, "A peer cannot use this tunnel's own public key.")
            }
        }

        if (cfg.ok) {
            if (cfg.addresses.isEmpty()) warn(0, "No Address is set, so the tunnel will carry no traffic.")
            if (cfg.peers.isEmpty()) warn(0, "No [Peer] sections yet.")
        }
        return cfg
    }

    private fun interfaceKey(
        cfg: ParsedConfig, n: Int, key: String, lkey: String, value: String,
        err: (Int, String) -> Boolean, warn: (Int, String) -> Boolean,
    ) {
        when (lkey) {
            "privatekey" ->
                if (Keys.isValid(value)) cfg.privateKey = value else err(n, "PrivateKey is not a valid WireGuard key.")
            "address" -> splitList(value).forEach { a ->
                if (Net.version(a) != null) cfg.addresses.add(a) else err(n, "“$a” is not a valid address.")
            }
            "dns" -> splitList(value).forEach { d ->
                if (Net.isIp(d) || HOST_RE.matches(d)) cfg.dns.add(d)
                else err(n, "“$d” is not a valid DNS server or search domain.")
            }
            "listenport" ->
                smallNumber(value, 65535)?.let { cfg.listenPort = it }
                    ?: err(n, "ListenPort must be a number from 0 to 65535.")
            "mtu" ->
                smallNumber(value, 65535)?.takeIf { it >= 576 }?.let { cfg.mtu = it }
                    ?: err(n, "MTU must be a number from 576 to 65535.")
            "fwmark" -> {
                val okMark = value.equals("off", true) ||
                    Regex("0x[0-9a-fA-F]{1,8}").matches(value) ||
                    (Regex("\\d{1,10}").matches(value) && value.toLong() < 4294967296L)
                if (!okMark) err(n, "FwMark must be a 32-bit number or “off”.")
                else if (!value.equals("off", true)) warn(n, "FwMark has no effect on Android; it will be ignored.")
            }
            "includedapplications", "excludedapplications" -> {
                val target = if (lkey == "includedapplications") cfg.includedApps else cfg.excludedApps
                splitList(value).forEach { pkg ->
                    if (PACKAGE_RE.matches(pkg)) target.add(pkg) else err(n, "“$pkg” is not a valid app package name.")
                }
            }
            in IGNORED_INTERFACE_KEYS ->
                warn(n, "“$key” is a wg-quick option that Burrow does not run; it will be ignored.")
            else -> err(n, "Unknown [Interface] option “$key”.")
        }
    }

    private fun peerKey(peer: Peer, n: Int, key: String, lkey: String, value: String, err: (Int, String) -> Boolean) {
        when (lkey) {
            "publickey" ->
                if (Keys.isValid(value)) peer.publicKey = value else err(n, "PublicKey is not a valid WireGuard key.")
            "presharedkey" ->
                if (Keys.isValid(value)) peer.presharedKey = value else err(n, "PresharedKey is not a valid WireGuard key.")
            "allowedips" -> splitList(value).forEach { a ->
                if (Net.version(a) != null) peer.allowedIps.add(a) else err(n, "“$a” is not a valid IP range.")
            }
            "endpoint" ->
                if (validEndpoint(value)) peer.endpoint = value
                else err(n, "Endpoint must look like host:port or [IPv6]:port.")
            "persistentkeepalive" ->
                if (value.equals("off", true)) peer.persistentKeepalive = 0
                else smallNumber(value, 65535)?.let { peer.persistentKeepalive = it }
                    ?: err(n, "PersistentKeepalive must be a number of seconds or “off”.")
            else -> err(n, "Unknown [Peer] option “$key”.")
        }
    }

    /** The backend's config for [text], or a [ConfigProblem] saying what is wrong with it. */
    fun toBackendConfig(text: String): Config {
        val parsed = parse(text)
        parsed.errors.firstOrNull()?.let { throw ConfigProblem(it.toString()) }
        return try {
            Config.parse(ByteArrayInputStream(parsed.toBackendText().toByteArray()))
        } catch (e: BadConfigException) {
            throw ConfigProblem("The WireGuard backend refused this config: ${e.section} ${e.location} (${e.reason}).")
        } catch (e: IOException) {
            throw ConfigProblem(e.message ?: "Could not read this config.")
        }
    }
}
