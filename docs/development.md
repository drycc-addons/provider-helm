# Addon development

Start with the closest implementation: Generic for native Kubernetes resources,
Valkey for an operator custom resource. The smaller starting points are
`templates/native-addon/` and `templates/operator-addon/`.

Each starting point contains:

- `files/<kind>/`: the three class declaration inputs;
- `instance/`: namespaced instance template examples using `.Values.instance`;
- `fixtures/instance-values.yaml`: a minimal selected-addon render input;
- `fixtures/invalid-reserved-dispatch/`: declarations that must fail because a
  plan reaches `addon` or `instance`;
- `fixtures/invalid-unbounded-map/`: declarations that must fail because an open
  map lacks the required CEL key bound.

Copy one class directory into `charts/provider-helm/files/`, copy and adapt its
instance templates into `charts/provider-helm/templates/<addon>/`, and guard
those templates with the selected directory name. Dispatch support is derived
from declaration directories. Keep user-facing kind and plan changes explicit,
and follow the [API contract](../../api/docs/provider-contract.md) rather than
copying its rules into repository documentation.

Validate declarations and the catalog without network access:

```bash
python3 -m conformance sources \
  --provider provider-helm=../provider-helm/charts/provider-helm/files
helm template drycc-addons-helm charts/provider-helm \
  --namespace crossplane-system | \
  (cd ../api && python3 -m conformance manifests --manifest -)
```

Run the first command from `../api`, or use `make test-chart` here to use the
repository's offline container wiring. The invalid development fixtures are
expected to fail; `make test-unit` asserts their exact rejection classes.

Render every plan with representative parameters. Unsupported addon selections
must fail. Check that selected-addon output has no catalog, operator, CRD,
Provider, ProviderConfig, or cluster RBAC resources and that its connection
Secret is `<release-name>-connection` in the release namespace.

Run `make test` and the kind lifecycle before committing a new addon. Operator
installation belongs only in the documented cluster prerequisites and E2E setup.
