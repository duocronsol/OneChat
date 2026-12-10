#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-only
# Isolated qualification only; never apt install, promote, or restart.
set -euo pipefail
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
[[ $(dpkg --print-architecture) == amd64 ]]
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]]
[[ $(go version | awk '{print $3}') == go1.26.0 ]]
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
cd "$stage"
apt-get download libopus-dev=1.4-1build1 libopus0=1.4-1build1
sha256sum -c "$base/deploy/conference-opus-linux-amd64.lock"
for deb in ./*.deb; do dpkg-deb -x "$deb" root; done
export CGO_ENABLED=1
export CGO_CFLAGS="-I$stage/root/usr/include"
export CGO_LDFLAGS="$stage/root/usr/lib/x86_64-linux-gnu/libopus.a -lm"
cd "$base"
go test -tags onechat_opus ./media -run '^TestConference' -count=1
go test -race -tags onechat_opus ./media -run '^TestConference' -count=1
go test -tags onechat_opus ./... -count=1
