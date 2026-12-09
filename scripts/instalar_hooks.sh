#!/usr/bin/env bash
# Instala los hooks versionados en este clon (una sola vez).
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
git config core.hooksPath .githooks
echo "hooks instalados: $(git config core.hooksPath)"
