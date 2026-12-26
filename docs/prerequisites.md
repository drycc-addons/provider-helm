# Prerequisites

## Shared Addons stack

Install and make healthy in this order before installing this provider:

1. `runtime` with Crossplane 2.5.x, `function-patch-and-transform:v0.11.3`, and
   `crossplane-contrib/provider-helm:v1.2.0`.
2. Exact managed-resource activation `releases.helm.m.crossplane.io`.
3. `api`, which owns `addonclasses.addons.drycc.dev`.

The runtime fixture at
`../runtime/_tests/fixtures/provider-helm-values.yaml` supplies the reviewed
upstream Provider configuration and names its service account `provider-helm`.
The catalog binds its least-privilege ClusterRole to that account in the catalog
release namespace. Install runtime and this catalog in the same namespace,
normally `crossplane-system`.

The reviewed local dependency revisions are API `e7a979f` and runtime `e229635`.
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

## Valkey high availability and client access

The `small` and larger plans use Valkey Cluster's native primary/replica and
shard model, not the platform Valkey chart's Sentinel/HAProxy sidecar. Use at
least one replica per shard for high availability. Review each plan's resource
and persistence settings before production; persistence is enabled by default
and uses the `Retain` reclaim policy.

The operator creates a headless Service named after the Helm release, and the
connection Secret publishes that same host on port 6379. Clients must support
Valkey Cluster discovery and follow `MOVED` redirects to node addresses. Do not
apply the platform sidecar's HAProxy weight or Sentinel configuration to this
Operator implementation.

Validate HA with a controlled `CLUSTER FAILOVER` on a replica, then confirm its
ValkeyNode becomes primary, the old primary rejoins as a replica, and cluster
reads and writes continue through the headless Service. Back up persistent data
independently of replication and test restoration during operator upgrades.

## Local verification

Install `helm`, `kubectl`, `kind`, `python3`, and Podman through the environment
owner. Tests build from `${DEV_REGISTRY}/drycc/python-dev:latest`;
`DEV_REGISTRY` is required and has no repository default. The kind test also needs
the sibling `api` and `runtime` checkouts and the local
`docker.io/valkey/valkey:8-alpine` image used for the Generic workload.

No cloud account or cloud resource is required.
