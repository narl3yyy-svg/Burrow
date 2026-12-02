# Release signing

Every Burrow release has a `SHA256SUMS` file listing all of its files, signed
with Burrow's release key in [minisign](https://jedisct1.github.io/minisign/)'s
format (`SHA256SUMS.minisig`). The release workflow signs it when the secret
is set and skips the signature cleanly when it isn't: a release without it is
still built and published.

| What | How | Needs |
|---|---|---|
| **SHA256SUMS** (all release files) | minisign signature, checked by `tools/verify-release.sh` | secret `MINISIGN_SECRET_KEY` |

## How it works

- **Publishing:** push a version tag (`git tag v1.0.0 && git push origin v1.0.0`).
  `.github/workflows/release.yml` checks the tag matches `burrow/__init__.py`
  and that `RELEASE_NOTES.md` has a `## v<version> ` section, runs the
  self-tests, makes `Burrow-<version>.tar.gz` and `.zip` from the tag, writes
  `SHA256SUMS`, signs it with `scripts/release_sign.py` and publishes the
  release. CI doesn't need the minisign program.
- **Public key:** `burrow-release.pub` in the repository, also built into
  `tools/verify-release.sh`:
  `RWRhOMD0EYkFiUolG6Q/nBIYK7zm9h3aNEReWok4acV1fBTFu+LPDyyn`
- **Secret key:** `ReleaseSigningKeys/burrow-release.key`, next to the
  repository on the release maintainer's computer. Keep a backup. Paste the
  whole file (both lines) as the repository secret `MINISIGN_SECRET_KEY`
  (*GitHub → the repository → Settings → Secrets and variables → Actions →
  New repository secret*).
- **Checking a release:** `tools/verify-release.sh <folder>` checks the
  signature with `minisign` if it's installed, otherwise with OpenSSL 3
  (Ubuntu 22.04+, Debian 12+), then each downloaded file against
  `SHA256SUMS`. It fails if the signature or a checksum doesn't match. By
  hand: `minisign -Vm SHA256SUMS -P <public key>`, then
  `sha256sum -c --ignore-missing SHA256SUMS`.
- **A new key**, if this one is ever lost or leaked:
  `python3 scripts/release_sign.py keygen <folder>`. Then replace
  `burrow-release.pub`, the key in `tools/verify-release.sh` and the secret.
  Releases signed with the old key no longer check against the new one.
