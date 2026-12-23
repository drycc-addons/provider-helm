#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
command -v helm >/dev/null || {
  echo "helm is required" >&2
  exit 2
}

mkdir -p _dist
version="${CHART_VERSION:-$(helm show chart charts/provider-helm | awk '/^version:/ {print $2}')}"
test -n "$version" || {
  echo "chart version is empty" >&2
  exit 2
}
helm package charts/provider-helm --version "$version" --destination _dist
