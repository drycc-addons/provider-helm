# Prerequisites

## Shared Addons stack

Install and make healthy in this order before installing this provider:

1. `runtime` with Crossplane 2.5.x, `function-patch-and-transform:v0.11.3`, and
   `crossplane-contrib/provider-helm:v1.2.0`.
2. Exact managed-resource activation `releases.helm.m.crossplane.io`.
3. `api`, which owns `addonclasses.addons.drycc.cc`.

The runtime fixture at
`../runtime/_tests/fixtures/provider-helm-values.yaml` supplies the reviewed
upstream Provider configuration and names its service account `provider-helm`.
The catalog binds its least-privilege ClusterRole to that account in the catalog
release namespace. Install runtime and this catalog in the same namespace,
normally `crossplane-system`.

The reviewed local dependency revisions are API `52d3317` and runtime `9a6c8a6`.
Use their current installation and upgrade documents for shared-stack changes.

## Valkey Operator

Valkey is the only operator-backed addon in this package. Install the operator
and its CRDs once as a cluster prerequisite before creating a Valkey XR:

```bash
helm upgrade --install valkey-operator valkey-operator \
  --repo https://valkey.io/valkey-helm/ --version 0.1.1 \
  --namespace valkey-system --create-namespace --wait --timeout 10m
kubectl wait --for=condition=Established --timeout=5m \
  crd/valkeyclusters.valkey.io crd/valkeynodes.valkey.io
```

The operator installation requires permission to install cluster-scoped CRDs and
RBAC. The provider chart neither bundles nor upgrades that operator. Generic
addons have no third-party operator prerequisite.

## Local verification

Install `helm`, `kubectl`, `kind`, `python3`, and Podman through the environment
owner. Tests build from `${DEV_REGISTRY}/drycc/python-dev:${CODENAME}`; both
variables are required and have no repository default. The kind test also needs
the sibling `api` and `runtime` checkouts and the local
`docker.io/valkey/valkey:8-alpine` image used for the Generic workload.

No cloud account or cloud resource is required.
