#!/usr/bin/env bash
set -euo pipefail

VERSION="8.30.1"
ARCHIVE="gitleaks_${VERSION}_linux_x64.tar.gz"
CHECKSUM="551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"
DEST="${1:-/tmp/gitleaks-bin}"

mkdir -p "${DEST}"
tmpdir="$(mktemp -d)"
trap 'rm -rf "${tmpdir}"' EXIT

curl -fsSL "https://github.com/gitleaks/gitleaks/releases/download/v${VERSION}/${ARCHIVE}" -o "${tmpdir}/${ARCHIVE}"
echo "${CHECKSUM}  ${tmpdir}/${ARCHIVE}" | sha256sum -c -
tar -xzf "${tmpdir}/${ARCHIVE}" -C "${tmpdir}" gitleaks
install -m 0755 "${tmpdir}/gitleaks" "${DEST}/gitleaks"
"${DEST}/gitleaks" version
