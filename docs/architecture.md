# Architecture

## One package, two rendering modes

The only published chart is `provider-helm`. Its reserved values are `addon:
""` and `instance: {}`. Empty `addon` renders the catalog. A supported nonempty
value renders only that addon; any other value fails rendering.

Each class declaration under `charts/provider-helm/files/<addon>/` produces an
AddonClass, a namespaced Crossplane v2 XRD, and one default Composition. The
declaration directory supplies the AddonClass name and Composition `addon`
value. Class identity, plan, schema, reserved-input, and connection rules are
defined by the [API provider contract](../../api/docs/provider-contract.md).

The catalog also renders one `helm.m.crossplane.io` ClusterProviderConfig using
injected identity and RBAC limited to the Kubernetes resources emitted by the
supported instance templates. The shared runtime owns Crossplane, Composition
functions, and the upstream Helm Provider deployment.

## Composition and instance flow

Every Composition creates a namespaced `helm.m.crossplane.io/v1beta1 Release`
with chart name `provider-helm`, the catalog's `.Chart.Version`, and the
configured OCI `repository`. The base values contain only the selected `addon`
and an empty `instance` map. Defaults, parameters, and overrides are merged into
`instance` in that order. Platform overrides therefore have highest priority.

The Release name and target namespace come from the XR. Instance templates emit
namespaced workload or operator custom resources plus `<xr-name>-connection`.
The Composition writes that name to `status.connectionSecretName` and waits for
the Helm Release to reach `deployed` before marking the XR ready.

Operators, CRDs, upstream Providers, ProviderConfig, XRDs, Compositions,
AddonClasses, and cluster RBAC are catalog or cluster prerequisites and are
forbidden from instance rendering. Valkey instances require the separately
installed Valkey Operator; Generic instances use native StatefulSets.

## Repository boundaries

`templates/native-addon/` and `templates/operator-addon/` are development
sources, not additional Helm packages. Their valid declarations pass API source
conformance; invalid fixtures intentionally demonstrate reserved dispatch and
unbounded-map rejection.
