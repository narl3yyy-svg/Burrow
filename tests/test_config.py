import unittest

from burrow import config, keys

PRIV = keys.generate_private_key()
PEER = keys.public_key(keys.generate_private_key())
PSK = keys.generate_private_key()

FULL = f"""# exported from a VPN provider
[Interface]
PrivateKey = {PRIV}
Address = 10.8.0.2/24, fd00::2/64
DNS = 10.8.0.1, 2606:4700:4700::1111, corp.example
MTU = 1420
ListenPort = 51820
PostUp = iptables -A FORWARD -i %i -j ACCEPT

[Peer]
PublicKey = {PEER}
PresharedKey = {PSK}
AllowedIPs = 0.0.0.0/0, ::/0
Endpoint = vpn.example.com:51820
PersistentKeepalive = 25
"""


class ParseTests(unittest.TestCase):
    def test_full_config(self):
        cfg = config.parse(FULL)
        self.assertTrue(cfg.ok, cfg.issues)
        self.assertEqual(cfg.addresses, ["10.8.0.2/24", "fd00::2/64"])
        self.assertEqual(cfg.dns_servers, ["10.8.0.1", "2606:4700:4700::1111"])
        self.assertEqual(cfg.mtu, 1420)
        self.assertEqual(cfg.listen_port, 51820)
        self.assertEqual(len(cfg.peers), 1)
        p = cfg.peers[0]
        self.assertEqual((p.public_key, p.preshared_key, p.persistent_keepalive), (PEER, PSK, 25))
        self.assertTrue(cfg.routes_all_ipv4 and cfg.routes_all_ipv6 and cfg.full_tunnel)
        self.assertEqual(cfg.public_key, keys.public_key(PRIV))
        self.assertEqual(len(cfg.warnings), 1)  # PostUp is ignored
        self.assertIn("PostUp", cfg.warnings[0].message)

    def test_networkmanager_output_drops_wg_quick_hooks(self):
        out = config.parse(FULL).to_networkmanager()
        self.assertNotIn("PostUp", out)
        self.assertIn("AllowedIPs = 0.0.0.0/0, ::/0", out)
        again = config.parse(out)
        self.assertTrue(again.ok)
        self.assertEqual(again.peers[0].endpoint, "vpn.example.com:51820")

    def test_keys_and_sections_are_case_insensitive(self):
        cfg = config.parse(f"[interface]\nprivatekey={PRIV}\naddress=10.0.0.2/32\n[PEER]\npublickey={PEER}\n")
        self.assertTrue(cfg.ok, cfg.issues)

    def test_split_tunnel(self):
        cfg = config.parse(f"[Interface]\nPrivateKey={PRIV}\nAddress=10.0.0.2/32\n"
                           f"[Peer]\nPublicKey={PEER}\nAllowedIPs=10.0.0.0/24\n")
        self.assertFalse(cfg.full_tunnel)

    def test_template_is_valid(self):
        cfg = config.parse(config.template())
        self.assertTrue(cfg.ok)
        self.assertTrue(cfg.warnings)  # no address / peers yet

    def assertError(self, text, fragment, line=None):
        cfg = config.parse(text)
        self.assertFalse(cfg.ok, f"expected an error for:\n{text}")
        msgs = " | ".join(str(i) for i in cfg.errors)
        self.assertIn(fragment, msgs)
        if line is not None:
            self.assertEqual(cfg.errors[0].line, line)

    def test_errors(self):
        base = f"[Interface]\nPrivateKey = {PRIV}\n"
        self.assertError("", "[Interface] section is required")
        self.assertError("[Interface]\nAddress = 10.0.0.1/24\n", "needs a PrivateKey")
        self.assertError("[Interface]\nPrivateKey = nope\n", "not a valid WireGuard key", 2)
        self.assertError(base + "Address = 10.0.0.300/24\n", "not a valid address", 3)
        self.assertError(base + "ListenPort = 70000\n", "ListenPort")
        self.assertError(base + "MTU = 100\n", "MTU")
        self.assertError(base + "Bogus = 1\n", "Unknown [Interface] option")
        self.assertError(base + "PrivateKey = " + PRIV + "\n", "more than once")
        self.assertError(base + "[Peer]\nAllowedIPs = 0.0.0.0/0\n", "needs a PublicKey")
        self.assertError(base + f"[Peer]\nPublicKey = {PEER}\nEndpoint = nohost\n", "Endpoint")
        self.assertError(base + f"[Peer]\nPublicKey = {PEER}\nAllowedIPs = 10.0.0.0/33\n", "valid IP range")
        self.assertError(base + f"[Peer]\nPublicKey = {PEER}\n[Peer]\nPublicKey = {PEER}\n", "same PublicKey")
        self.assertError(base + "[Interface]\n", "Only one [Interface]")
        self.assertError(base + "[Wat]\n", "Unknown section")
        self.assertError("PrivateKey = x\n", "must be inside")
        self.assertError(base + "garbage line\n", "Key = Value")
        self.assertError(base + "FwMark = 0x1FFFFFFFF\n", "FwMark")
        self.assertError(base + "FwMark = 99999999999\n", "FwMark")

    def test_parse_strict(self):
        with self.assertRaises(config.ConfigError):
            config.parse_strict("[Interface]\n")
        self.assertTrue(config.parse_strict(FULL).ok)

    def test_endpoints(self):
        good = ["1.2.3.4:51820", "vpn.example.com:1", "[2001:db8::1]:51820", "host:65535"]
        bad = ["1.2.3.4", "2001:db8::1:51820", "[2001:db8::1]", "host:0", "host:65536",
               ":51820", "-bad-.com:1", "[1.2.3.4]:5"]
        for e in good:
            self.assertTrue(config.valid_endpoint(e), e)
        for e in bad:
            self.assertFalse(config.valid_endpoint(e), e)

    def test_names(self):
        for ok in ["wg0", "home", "work-vpn", "a.b_c=d+e", "x" * 15]:
            self.assertTrue(config.valid_name(ok), ok)
        for bad in ["", "x" * 16, "has space", "slash/x", "..", ".", "émoji"]:
            self.assertFalse(config.valid_name(bad), bad)


if __name__ == "__main__":
    unittest.main()
