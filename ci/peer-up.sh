#!/usr/bin/env bash
# The WireGuard peer for the emulator tests, on the CI runner (never run this
# on a desktop: it adds an interface and firewall rules).
#
# wg0 = 10.99.0.1/24, listening on UDP 51820. The emulator reaches the runner
# at 10.0.2.2, so the app's endpoint is 10.0.2.2:51820. Traffic from the
# tunnel to anywhere else is NATed out, for the full-tunnel test.
set -euo pipefail
[ "${GITHUB_ACTIONS:-}" = "true" ] || { echo "CI only" >&2; exit 1; }
cd "$(dirname "$0")"
sudo apt-get install -y -q wireguard-tools >/dev/null

keys="$RUNNER_TEMP/wg"
mkdir -p "$keys"
umask 077
wg genkey > "$keys/server.key"
wg pubkey < "$keys/server.key" > "$keys/server.pub"
wg genkey > "$keys/client.key"
wg pubkey < "$keys/client.key" > "$keys/client.pub"

# wg itself may only read files in /etc/wireguard (AppArmor on the runner).
sudo install -d -m 700 /etc/wireguard
printf '[Interface]\nPrivateKey = %s\nListenPort = 51820\n\n[Peer]\nPublicKey = %s\nAllowedIPs = 10.99.0.2/32\n' \
  "$(cat "$keys/server.key")" "$(cat "$keys/client.pub")" | sudo tee /etc/wireguard/burrow-ci.conf >/dev/null
sudo ip link add wg0 type wireguard
sudo wg setconf wg0 /etc/wireguard/burrow-ci.conf
sudo ip address add 10.99.0.1/24 dev wg0
sudo ip link set wg0 up

sudo sysctl -q -w net.ipv4.ip_forward=1
out=$(ip route show default | awk '{print $5; exit}')
sudo iptables -t nat -A POSTROUTING -s 10.99.0.0/24 -o "$out" -j MASQUERADE
sudo iptables -I FORWARD 1 -i wg0 -o "$out" -j ACCEPT
sudo iptables -I FORWARD 1 -i "$out" -o wg0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT

nohup python3 probe_server.py 10.99.0.1 8080 > "$RUNNER_TEMP/probe-server.log" 2>&1 &
# Up, and refusing anything that doesn't come through the tunnel:
for _ in $(seq 50); do [ "$(curl -s -o /dev/null -w '%{http_code}' http://10.99.0.1:8080/ok)" = 403 ] && break; sleep 0.2; done
[ "$(curl -s -o /dev/null -w '%{http_code}' http://10.99.0.1:8080/ok)" = 403 ]

echo "::add-mask::$(cat "$keys/client.key")"
{
  echo "PEER_PUBLIC_KEY=$(cat "$keys/server.pub")"
  echo "CLIENT_PRIVATE_KEY=$(cat "$keys/client.key")"
} >> "$GITHUB_ENV"
sudo wg show wg0
