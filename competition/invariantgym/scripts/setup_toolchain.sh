#!/usr/bin/env bash
# Downloads the pinned Solidity toolchain the grader needs: Foundry 1.8.5 (forge), solc 0.8.28 and, only for
# drawing fresh targets from the generator, Gambit 1.0.6. Every file is checked against its sha256.
# No sudo, no package manager, no build: plain release binaries into $IGYM_TOOLS (default ~/.invariantgym/bin).
# Takes about 30 s. Prints the PATH line to use.
#
#   source scripts/setup_toolchain.sh        # or: bash scripts/setup_toolchain.sh && export PATH=...
set -euo pipefail

IGYM_TOOLS=${IGYM_TOOLS:-$HOME/.invariantgym/bin}
SVM_DIR=${SVM_DIR:-$HOME/.local/share/svm}
mkdir -p "$IGYM_TOOLS" "$SVM_DIR/0.8.28"

fetch() {  # fetch <url> <dest> <sha256>
  local url=$1 dest=$2 sum=$3
  if [ -f "$dest" ] && echo "$sum  $dest" | sha256sum -c --status; then return 0; fi
  curl -fsSL --retry 4 --retry-delay 3 "$url" -o "$dest.part"
  echo "$sum  $dest.part" | sha256sum -c --status || { echo "checksum mismatch: $url" >&2; rm -f "$dest.part"; exit 1; }
  mv "$dest.part" "$dest"
}

fetch https://github.com/foundry-rs/foundry/releases/download/v1.8.5/foundry_v1.8.5_linux_amd64.tar.gz \
  "$IGYM_TOOLS/foundry.tar.gz" 6c66ffcc55fa4249197721baa3098bc208014ea1d8aa04b2ed50ac6bccffb226
[ -x "$IGYM_TOOLS/forge" ] || tar -xzf "$IGYM_TOOLS/foundry.tar.gz" -C "$IGYM_TOOLS" forge

fetch "https://binaries.soliditylang.org/linux-amd64/solc-linux-amd64-v0.8.28+commit.7893614a" \
  "$SVM_DIR/0.8.28/solc-0.8.28" 9a0fb7e0db2c0641dbae1c5cc645dc686820c83af516226abb1c0a2f76636f25
chmod +x "$SVM_DIR/0.8.28/solc-0.8.28"

fetch https://github.com/Certora/gambit/releases/download/v1.0.6/gambit-linux-v1.0.6 \
  "$IGYM_TOOLS/gambit" 76321d84564ff4d8222bfb359f1fe67eae69f21e689dbc9c23760257a94864fa
chmod +x "$IGYM_TOOLS/gambit"

export PATH="$IGYM_TOOLS:$PATH"
export INVARIANTGYM_FORGE="$IGYM_TOOLS/forge" INVARIANTGYM_GAMBIT="$IGYM_TOOLS/gambit" SVM_DIR
"$IGYM_TOOLS/forge" --version | head -n 1
echo "export PATH=\"$IGYM_TOOLS:\$PATH\" INVARIANTGYM_FORGE=\"$IGYM_TOOLS/forge\" INVARIANTGYM_GAMBIT=\"$IGYM_TOOLS/gambit\" SVM_DIR=\"$SVM_DIR\""
