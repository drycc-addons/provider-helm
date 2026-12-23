# Build and release

The repository publishes exactly one OCI chart named `provider-helm`; Generic,
Valkey, and development templates have no independent packages or release tags.
`charts/provider-helm/Chart.yaml` is the only base version source.

Build locally without editing tracked source:

```bash
make build
make build CHART_VERSION=0.1.0-testing.42
git diff --exit-code
```

Each command writes one ignored `_dist/provider-helm-<version>.tgz`. Tests and
builds must not run `helm dependency update`, rewrite declarations, or change
`Chart.yaml`.

Woodpecker runs strict tests, then dedicated kind E2E, then publication.
Publication behavior is:

- non-tag: `<base>-testing.<pipeline-number>` under
  `oci://$DRYCC_REGISTRY/$CI_REPO_OWNER/charts-testing/provider-helm`;
- tag: the tag must equal `v` plus the base chart version and publishes the base
  version under `oci://$DRYCC_REGISTRY/$CI_REPO_OWNER/charts/provider-helm`.

The publisher checks the complete OCI reference before packaging. An existing
tag refuses overwrite. Only explicit manifest-absence responses permit a first
push; unavailable registries and misleading `not found` errors fail closed.
`DRYCC_REGISTRY` and registry credentials are injected only into publication.
`DEV_REGISTRY` is required for test-image injection and never receives a
default. The E2E scripts do not consume registry or codename secrets.

A bundle version advances when any contained class or instance template changes.
Test the complete package and both addon lifecycles before creating the matching
single repository tag. Do not create per-service tags.
