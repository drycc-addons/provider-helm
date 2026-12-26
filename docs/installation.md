# Installation and upgrades

## Install the catalog

Complete the runtime health checks and API installation in
[Prerequisites](prerequisites.md) first. For a source runtime checkout, resolve
its locked dependency as installation setup rather than during offline tests:

```bash
bash ../runtime/_scripts/dependencies.sh
helm upgrade --install drycc-addons-runtime ../runtime/charts/runtime \
  --namespace crossplane-system --create-namespace \
  --values ../runtime/_tests/fixtures/provider-helm-values.yaml \
  --wait --timeout 15m
kubectl wait --for=condition=Healthy --timeout=10m \
  provider/provider-helm function/function-patch-and-transform
helm upgrade --install drycc-addons-api ../api/charts/api \
  --namespace crossplane-system --wait --timeout 5m
```

Install this chart with empty `addon` and the OCI repository that contains the
same package version:

```bash
helm upgrade --install drycc-addons-provider-helm charts/provider-helm \
  --namespace crossplane-system --create-namespace \
  --set-string addon="" \
  --set repository=oci://registry.drycc.dev/drycc-addons/charts-testing \
  --set plainHTTP=false --wait --timeout 5m
kubectl wait --for=condition=Established --timeout=5m \
  crd/generic.addons.drycc.dev crd/valkey.addons.drycc.dev
```

For a published stable package, use the chart archive or OCI reference and
`oci://<registry>/<owner>/charts` as `repository`. Keep `plainHTTP` false outside
isolated tests. Do not select an addon during catalog installation.

## Upgrade

Upgrade runtime, API, and provider independently according to their owners'
requirements. Package and publish the complete `provider-helm` bundle before
upgrading the catalog. Reuse the same values and set the Composition repository
to the channel containing the new package:

```bash
helm upgrade drycc-addons-provider-helm _dist/provider-helm-<version>.tgz \
  --namespace crossplane-system --reuse-values --wait --timeout 5m
```

The new `.Chart.Version` updates every Composition. Existing Releases reconcile
to that chart version; wait for their `status.atProvider.state` to become
`deployed` and verify application readiness. Test the complete bundle together.
Do not uninstall a catalog while XRs still depend on it, and do not delete XRs or
operator CRDs as part of a chart upgrade.

Instances are reconciled by their XRs and Releases, not by running `helm install`
with a selected addon on a live cluster. Direct `helm template --set addon=...`
is reserved for development and conformance checks.
