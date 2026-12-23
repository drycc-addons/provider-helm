# Drycc Addons Helm Provider

`provider-helm` is the reference Drycc Addon provider. One chart package contains
the Generic and Valkey class catalog and their namespaced instance templates.
It does not publish per-addon charts or install Crossplane, the shared Addon API,
or third-party operators.

## Layout

```text
charts/provider-helm/
  files/<addon>/                 # meta.yaml, plans.yaml, schema.yaml
  templates/                    # catalog and dispatch
  templates/generic/            # native Kubernetes instance
  templates/valkey/             # operator-backed instance
templates/native/                # development starting point and fixtures
templates/operator/              # development starting point and fixtures
_tests/                          # ordered kind lifecycle
```

With `addon: ""`, the chart renders XRDs, Compositions, AddonClasses, the Helm
ClusterProviderConfig, and least-privilege RBAC. A Composition selects exactly
one addon and passes merged values through `instance`. Instance rendering cannot
emit catalog, operator, CRD, Provider, or cluster RBAC resources.

## Verify

The test environment requires `DEV_REGISTRY`, `CODENAME`, and sibling `api` and
`runtime` checkouts. For an already-built test image, `TEST_IMAGE` can be set
explicitly.

```bash
make test
make build
git diff --exit-code
make test-e2e
```

The E2E target creates and deletes an owned kind cluster. It uses an ephemeral
in-cluster OCI registry and never publishes to an external registry.

## Documentation

- [Architecture](docs/architecture.md)
- [Prerequisites](docs/prerequisites.md)
- [Installation and upgrades](docs/installation.md)
- [Addon development](docs/development.md)
- [Build and release](docs/release.md)

The API field contract belongs to
[`../api/docs/provider-contract.md`](../api/docs/provider-contract.md); runtime
installation and upgrade rules belong to [`../runtime/docs`](../runtime/docs).
