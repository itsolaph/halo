#!/usr/bin/env bash
# Fetch the pinned third-party Solidity libraries into corpus/vendor (only needed to rebuild targets;
# targets/*.json already carry flattened sources and precompiled mutants).
set -euo pipefail
cd "$(dirname "$0")/../corpus"
mkdir -p vendor
get() {
  local name=$1 url=$2 rev=$3
  [ -d "vendor/$name/.git" ] || git clone -q "$url" "vendor/$name"
  git -C "vendor/$name" fetch -q --depth 1 origin "$rev"
  git -C "vendor/$name" checkout -q "$rev"
  echo "$name @ $(git -C "vendor/$name" rev-parse --short HEAD)"
}
get openzeppelin-contracts https://github.com/OpenZeppelin/openzeppelin-contracts.git c64a1edb67b6e3f4a15cca8909c9482ad33a02b0
get solady https://github.com/Vectorized/solady.git acd959a
get solmate https://github.com/transmissions11/solmate.git 89365b8
