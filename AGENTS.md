# Drycc Addons Helm Provider — Agent Instructions

> Component of the Drycc Workflow platform. `../workflow/AGENTS.md` defines the
> platform-wide rules and integration architecture and applies in full here.
> This file adds only repository-specific rules; update it in the same commit
> that changes them. The API provider contract belongs to
> `../api/docs/provider-contract.md`; do not duplicate it here.

## Ownership

- Publish exactly one chart named `provider-helm` from
  `charts/provider-helm`. Do not add per-addon OCI packages, catalog/backend
  charts, or per-service release tags.
- Keep each class declaration in `files/<addon>/` with exactly `meta.yaml`,
  `plans.yaml`, and `schema.yaml`. The directory name drives the AddonClass and
  Composition identity. Release repository and version wiring belongs to chart
  values and `.Chart.Version`, not class metadata.
- `addon` and `instance` are reserved dispatch values. Empty `addon` renders the
  catalog; a supported directory name renders only that addon. Reject all other
  selections and non-object instance values.
- Compositions merge defaults, parameters, and overrides into `instance` in that
  order. Never expose dispatch values through plans or user schemas.
- The API chart owns the AddonClass CRD; runtime owns Crossplane, functions, and
  upstream Providers. Third-party operators and their CRDs are documented
  cluster prerequisites, never instance output.

## Security and lifecycle

- Instance rendering is namespace-scoped and must not emit CRDs, operators,
  Providers, ProviderConfig, XRDs, Compositions, AddonClasses, or cluster RBAC.
- Catalog RBAC is limited to resources required by the shipped instance
  templates. Do not grant wildcard resources, wildcard verbs, or cluster-admin.
- Publish `<xr-name>-connection` in the XR namespace and keep one writer. Do not
  copy ProviderConfig credentials, user password Secrets, or unrelated operator
  credentials into connection data.
- Keep catalog resources under normal Helm lifecycle management so upgrades
  reconcile existing Compositions and Releases. Do not use hook deletion to
  simulate upgrades.

## Verification and release

- Add failing render/conformance tests before chart behavior. Exercise every
  plan with representative parameters and keep valid and invalid development
  fixtures for native and operator addons.
- Keep `test-style`, `test-unit`, and `test` strict and offline. Run API source
  and rendered-manifest conformance together with the provider tests.
- `make test-e2e` uses an owned kind cluster and must preserve its cleanup trap.
  Install runtime and wait for every configured package, then API, then this
  catalog. Verify both addon lifecycles, plan merging, connection Secrets,
  updates, upgrade, and deletion. Exercise the `small` Valkey plan with a
  controlled `CLUSTER FAILOVER` and cluster-mode reads and writes through the
  headless Service. Never contact cloud services.
- Package with `helm package --version`; never edit tracked files during builds.
  Non-tag testing packages use `1.0.0`; tag packages use the tag version
  without its leading `v`. Both channels package, authenticate, and push
  directly without an existence check, matching Drycc components.
