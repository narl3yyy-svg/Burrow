import unittest
from unittest import mock

from burrow import config, keys, nm

PRIV = keys.generate_private_key()
PEER = keys.public_key(keys.generate_private_key())


def cfg(allowed="0.0.0.0/0, ::/0", address="10.8.0.2/24, fd00::2/64", dns="10.8.0.1, fd00::1"):
    return config.parse_strict(
        f"[Interface]\nPrivateKey={PRIV}\nAddress={address}\nDNS={dns}\n"
        f"[Peer]\nPublicKey={PEER}\nAllowedIPs={allowed}\nEndpoint=1.2.3.4:51820\n")


class FakeNmcli:
    def __init__(self, listing="", active=""):
        self.calls = []
        self.listing, self.active = listing, active

    def __call__(self, *args, timeout=45):
        self.calls.append(args)
        if args[:2] == ("connection", "import"):
            with open(args[-1]) as f:
                self.imported = (args[-1], f.read())
            return "Connection 'x' (11111111-2222-3333-4444-555555555555) successfully added.\n"
        if "--active" in args:
            return self.active
        if args[-2:] == ("connection", "show"):
            return self.listing
        return ""


class NmTests(unittest.TestCase):
    def test_split_terse(self):
        self.assertEqual(nm.split_terse(r"Burrow\: home:uuid:wireguard:home:activated"),
                         ["Burrow: home", "uuid", "wireguard", "home", "activated"])
        self.assertEqual(nm.split_terse(r"a\\b:c"), ["a\\b", "c"])

    def test_active_tunnels_only_burrow_wireguard(self):
        fake = FakeNmcli(active="\n".join([
            r"Burrow\: home:u1:wireguard:home:activated",
            r"Ethernet:u2:802-3-ethernet:eno1:activated",
            r"other-wg:u3:wireguard:wg9:activated",
        ]))
        with mock.patch.object(nm, "_run", fake):
            act = nm.active_tunnels()
        self.assertEqual(list(act), ["home"])
        self.assertEqual(act["home"], nm.ActiveTunnel("home", "u1", "home", "activated"))

    def test_activate_full_tunnel(self):
        fake = FakeNmcli(listing=r"Burrow\: home:old-uuid:wireguard")
        with mock.patch.object(nm, "_run", fake):
            nm.activate("home", cfg())
        cmds = [c for c in fake.calls]
        self.assertIn(("connection", "delete", "uuid", "old-uuid"), cmds)  # stale profile replaced
        path, text = fake.imported
        self.assertTrue(path.endswith("/home.conf"))
        self.assertIn("AllowedIPs = 0.0.0.0/0, ::/0", text)
        modify = next(c for c in cmds if c[:2] == ("connection", "modify"))
        self.assertIn("Burrow: home", modify)
        self.assertEqual(modify[modify.index("connection.autoconnect") + 1], "no")
        self.assertIn("ipv4.dns-priority", modify)
        self.assertIn("ipv6.dns-priority", modify)
        self.assertIn("~.", modify)
        self.assertEqual(cmds[-1][-4:], ("connection", "up", "uuid",
                                         "11111111-2222-3333-4444-555555555555"))

    def test_activate_split_tunnel_keeps_system_dns(self):
        fake = FakeNmcli()
        with mock.patch.object(nm, "_run", fake):
            nm.activate("lab", cfg(allowed="10.0.0.0/24"))
        modify = next(c for c in fake.calls if c[:2] == ("connection", "modify"))
        self.assertNotIn("~.", modify)

    def test_dns_family_requires_address_family(self):
        fake = FakeNmcli()
        with mock.patch.object(nm, "_run", fake):
            nm.activate("v4", cfg(address="10.8.0.2/24"))
        modify = next(c for c in fake.calls if c[:2] == ("connection", "modify"))
        self.assertIn("ipv4.dns-priority", modify)
        self.assertNotIn("ipv6.dns-priority", modify)

    def test_failed_activation_removes_profile(self):
        fake = FakeNmcli()

        def run(*args, timeout=45):
            if "up" in args:
                raise nm.NMError("Connection activation failed")
            return fake(*args)

        with mock.patch.object(nm, "_run", run):
            with self.assertRaises(nm.NMError):
                nm.activate("home", cfg())
        self.assertEqual(fake.calls[-1][:3], ("connection", "delete", "uuid"))

    def test_uuid_parse_error(self):
        with self.assertRaises(nm.NMError):
            nm._uuid_from_import("something odd")


if __name__ == "__main__":
    unittest.main()
