#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-only
# Build a versioned candidate for a prepared Ubuntu 24.04 amd64 host.
# Never installs packages, replaces binaries, or restarts services.
set -euo pipefail
[[ $# == 1 || $# == 2 ]] || { echo "usage: $0 ABSOLUTE_OUTPUT_PATH [VERIFIED_ARCHIVE_DIRECTORY]" >&2; exit 2; }
[[ $1 == /* ]] || { echo "output must be absolute" >&2; exit 2; }
output=$1
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
[[ $(dpkg --print-architecture) == amd64 ]]
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]]
[[ $(go version | awk '{print $3}') == go1.26.0 ]]
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
cd "$stage"
if [[ $# == 2 ]]; then
  cp -- "$2/libopus-dev_1.4-1build1_amd64.deb" "$2/libopus0_1.4-1build1_amd64.deb" .
else
  apt-get download libopus-dev=1.4-1build1 libopus0=1.4-1build1
fi
sha256sum -c "$base/deploy/conference-opus-linux-amd64.lock"
for deb in ./*.deb; do dpkg-deb -x "$deb" root; done
export CGO_ENABLED=1 CGO_CFLAGS="-I$stage/root/usr/include"
export CGO_LDFLAGS="$stage/root/usr/lib/x86_64-linux-gnu/libopus.a -lm"
cd "$base"
go build -tags onechat_opus -o "$output" ./cmd/onechat-voice
echo "Candidate built; deploy only after regression and idle-call checks."
