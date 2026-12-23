#!/usr/bin/env bash
set -Eeuo pipefail
export LC_ALL=C

base_version="$(helm show chart charts/provider-helm | awk '/^version:/ {print $2}')"
test -n "$base_version"
: "${CI_REPO_OWNER:?CI_REPO_OWNER must be set}"
: "${DRYCC_REGISTRY:?DRYCC_REGISTRY must be set}"

if [[ -n "${CI_COMMIT_TAG:-}" ]]; then
  [[ "$CI_COMMIT_TAG" == "v$base_version" ]] || {
    echo "tag must be v$base_version" >&2
    exit 1
  }
  version="$base_version"
  channel=charts
else
  : "${CI_PIPELINE_NUMBER:?CI_PIPELINE_NUMBER must be set}"
  version="$base_version-testing.$CI_PIPELINE_NUMBER"
  channel=charts-testing
fi

repository="oci://$DRYCC_REGISTRY/$CI_REPO_OWNER/$channel"
reference="$repository/provider-helm:$version"
lookup_log="$(mktemp)"
trap 'rm -f "$lookup_log"' EXIT
if helm show chart "$reference" >/dev/null 2>"$lookup_log"; then
  echo "chart already exists; refusing to overwrite $reference" >&2
  exit 1
fi
if ! grep -Eiq '(^|[^[:alnum:]])(manifest unknown|name unknown|no such manifest)([^[:alnum:]]|$)' "$lookup_log"; then
  echo "could not verify that chart tag is absent: $reference" >&2
  cat "$lookup_log" >&2
  exit 1
fi

make build CHART_VERSION="$version"
printf '%s' "$CONTAINER_PASSWORD" | helm registry login "$DRYCC_REGISTRY" \
  --username "$CONTAINER_USERNAME" --password-stdin
helm push "_dist/provider-helm-$version.tgz" "$repository"
