#!/usr/bin/env bash
# Check a downloaded Burrow release: run it in the folder holding the files
# you downloaded from the GitHub release, together with SHA256SUMS and
# SHA256SUMS.minisig.
#
#   tools/verify-release.sh [FOLDER]
#
# The signature on SHA256SUMS must be from Burrow's release key (below; also
# burrow-release.pub in the repository), and every downloaded file listed in
# SHA256SUMS must match it. Uses minisign if installed, otherwise OpenSSL 3.
set -euo pipefail

# The release signing key (minisign; also burrow-release.pub in the repository).
# SHA256SUMS on each release is signed with it.
RELEASE_KEY="RWRhOMD0EYkFiUolG6Q/nBIYK7zm9h3aNEReWok4acV1fBTFu+LPDyyn"

# verify_minisig FILE SIGFILE PUBKEY_BASE64 -> 0 if good (minisign or OpenSSL 3)
verify_minisig() {
  local file="$1" sig="$2" pub="$3" w
  if command -v minisign >/dev/null; then
    minisign -Vqm "$file" -x "$sig" -P "$pub" >/dev/null 2>&1
    return
  fi
  command -v openssl >/dev/null && openssl version | grep -q "^OpenSSL [3-9]" || return 2
  w="$(mktemp -d)"
  # The public key: "Ed" + key id (8) + Ed25519 key (32) -> a PEM OpenSSL reads.
  printf '%s' "$pub" | base64 -d > "$w/pk" 2>/dev/null || { rm -rf "$w"; return 1; }
  [[ "$(head -c 2 "$w/pk")" == "Ed" && "$(stat -c %s "$w/pk" 2>/dev/null || wc -c < "$w/pk")" -eq 42 ]] || { rm -rf "$w"; return 1; }
  { printf '\x30\x2a\x30\x05\x06\x03\x2b\x65\x70\x03\x21\x00'; tail -c 32 "$w/pk"; } > "$w/pk.der"
  openssl pkey -pubin -inform DER -in "$w/pk.der" -out "$w/pk.pem" 2>/dev/null || { rm -rf "$w"; return 1; }
  # The signature: "ED" (BLAKE2b-512 prehashed) + key id + 64 bytes; then the
  # trusted comment and its own signature.
  sed -n 2p "$sig" | base64 -d > "$w/s" 2>/dev/null
  sed -n 4p "$sig" | base64 -d > "$w/gs" 2>/dev/null
  local trusted; trusted="$(sed -n 3p "$sig")"; trusted="${trusted#trusted comment: }"
  [[ "$(head -c 2 "$w/s")" == "ED" ]] || { rm -rf "$w"; return 1; }
  [[ "$(head -c 10 "$w/s" | tail -c 8 | od -An -tx1 | tr -d ' \n')" == "$(head -c 10 "$w/pk" | tail -c 8 | od -An -tx1 | tr -d ' \n')" ]] || { rm -rf "$w"; return 1; }
  tail -c 64 "$w/s" > "$w/sig64"
  openssl dgst -blake2b512 -binary "$file" > "$w/digest"
  { cat "$w/sig64"; printf '%s' "$trusted"; } > "$w/global"
  if openssl pkeyutl -verify -pubin -inkey "$w/pk.pem" -rawin -in "$w/digest" -sigfile "$w/sig64" >/dev/null 2>&1 \
     && openssl pkeyutl -verify -pubin -inkey "$w/pk.pem" -rawin -in "$w/global" -sigfile "$w/gs" >/dev/null 2>&1; then
    rm -rf "$w"; return 0
  fi
  rm -rf "$w"; return 1
}

die() { printf 'burrow: %s\n' "$*" >&2; exit 1; }

dir="${1:-.}"
cd "$dir" || die "No folder $dir"
[[ -f SHA256SUMS ]] || die "No SHA256SUMS here: download it from the release too."
[[ -f SHA256SUMS.minisig ]] || die "No SHA256SUMS.minisig here: download it from the release too."

rc=0; verify_minisig SHA256SUMS SHA256SUMS.minisig "$RELEASE_KEY" || rc=$?
if [[ $rc -eq 2 ]]; then
  die "Can't check the signature: install minisign (sudo apt install minisign) or OpenSSL 3."
elif [[ $rc -ne 0 ]]; then
  die "SHA256SUMS is NOT signed with Burrow's release key. Don't use these files."
fi
echo "Signature OK (Burrow release key)."

checked=0
while read -r _ name; do
  [[ -f "$name" ]] || continue
  grep -E "  ${name//./\\.}\$" SHA256SUMS | sha256sum -c --status - ||
    die "$name doesn't match the signed checksum. Don't use it; download it again."
  echo "Checksum OK: $name"
  checked=$((checked + 1))
done < SHA256SUMS
[[ $checked -gt 0 ]] || die "None of the files listed in SHA256SUMS are here."
