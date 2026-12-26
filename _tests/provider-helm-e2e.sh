#!/usr/bin/env bash
set -Eeuo pipefail

cluster_name="${KIND_CLUSTER_NAME:-provider-helm-e2e}"
context="kind-${cluster_name}"
system_namespace=crossplane-system
app_namespace=addon-fixtures
registry_namespace=addons-e2e
catalog_release=drycc-addons-provider-helm
api_root="${ADDON_API_ROOT:-../api}"
runtime_root="${ADDON_RUNTIME_ROOT:-../runtime}"
operator_version="${VALKEY_OPERATOR_VERSION:-0.1.1}"
xr_ready_timeout="${XR_READY_TIMEOUT:-10m}"
created=false
port_forward_pid=""
tmpdir="$(mktemp -d)"
mkdir -p _dist
diagnostics="${E2E_DIAGNOSTICS:-$PWD/_dist/provider-helm-e2e-diagnostics.log}"

cleanup() {
  local status=$?
  if [[ -n "$port_forward_pid" ]]; then
    kill "$port_forward_pid" >/dev/null 2>&1 || true
    wait "$port_forward_pid" >/dev/null 2>&1 || true
  fi
  if [[ "$status" -ne 0 ]]; then
    {
      kubectl --context "$context" get pods -A -o wide || true
      kubectl --context "$context" get providers,functions,addonclasses,compositions,xrds || true
      kubectl --context "$context" get releases.helm.m.crossplane.io -A || true
      kubectl --context "$context" get generic.addons.drycc.dev,valkey.addons.drycc.dev -A || true
      kubectl --context "$context" describe releases.helm.m.crossplane.io/generic-sample -n "$app_namespace" || true
      provider_revision="$(kubectl --context "$context" get provider/provider-helm -o jsonpath='{.status.currentRevision}' 2>/dev/null || true)"
      if [[ -n "$provider_revision" ]]; then
        kubectl --context "$context" logs -n "$system_namespace" "deployment/$provider_revision" --tail=200 || true
      fi
      kubectl --context "$context" logs -n "$system_namespace" deployment/crossplane --tail=100 || true
      kubectl --context "$context" logs -n valkey-system deployment/valkey-operator --tail=100 || true
      tail -100 "$tmpdir/helm.log" || true
    } >"$diagnostics" 2>&1
    printf 'E2E diagnostics written to %s\n' "$diagnostics" >&2
    tail -80 "$diagnostics" >&2 || true
  fi
  rm -rf "$tmpdir"
  if [[ "$created" == true ]]; then
    kind delete cluster --name "$cluster_name" >/dev/null
  fi
  exit "$status"
}
trap cleanup EXIT

for command in helm kubectl kind python3 podman; do
  command -v "$command" >/dev/null || {
    echo "$command is required" >&2
    exit 2
  }
done
[[ -d "$api_root/charts/api" ]] || { echo "api checkout is required at $api_root" >&2; exit 2; }
[[ -d "$runtime_root/charts/runtime" ]] || { echo "runtime checkout is required at $runtime_root" >&2; exit 2; }
if kind get clusters | grep -Fxq "$cluster_name"; then
  echo "kind cluster $cluster_name already exists; refusing to modify it" >&2
  exit 2
fi

create_args=(create cluster --name "$cluster_name" --wait 120s)
if [[ -n "${KIND_NODE_IMAGE:-}" ]]; then
  create_args+=(--image "$KIND_NODE_IMAGE")
fi
created=true
kind "${create_args[@]}"
export HELM_CONFIG_HOME="$tmpdir/helm-config"
export HELM_CACHE_HOME="$tmpdir/helm-cache"
export HELM_DATA_HOME="$tmpdir/helm-data"
: >"$tmpdir/helm.log"

# Resolve the reviewed runtime dependency only as E2E setup.
bash "$runtime_root/_scripts/dependencies.sh" >>"$tmpdir/helm.log" 2>&1
helm --kube-context "$context" upgrade --install drycc-addons-runtime \
  "$runtime_root/charts/runtime" --namespace "$system_namespace" --create-namespace \
  --values "$runtime_root/_tests/fixtures/provider-helm-values.yaml" \
  --wait --timeout 15m >>"$tmpdir/helm.log" 2>&1

kubectl --context "$context" get providers -o json >"$tmpdir/providers.json"
mapfile -t providers < <(python3 - "$tmpdir/providers.json" <<'PY'
import json
import sys
with open(sys.argv[1], encoding="utf-8") as stream:
    resources = json.load(stream)
for provider in resources["items"]:
    print(provider["metadata"]["name"])
PY
)
[[ "${#providers[@]}" -gt 0 ]]
for provider in "${providers[@]}"; do
  kubectl --context "$context" wait --for=condition=Healthy --timeout=10m "provider/$provider"
done
kubectl --context "$context" wait --for=condition=Healthy \
  --timeout=10m function/function-patch-and-transform
kubectl --context "$context" wait --for=condition=Established \
  --timeout=5m crd/releases.helm.m.crossplane.io

echo "Runtime and all configured providers are healthy"
helm --kube-context "$context" upgrade --install drycc-addons-api \
  "$api_root/charts/api" --namespace "$system_namespace" --create-namespace \
  --wait --timeout 5m >>"$tmpdir/helm.log" 2>&1
kubectl --context "$context" wait --for=condition=Established \
  --timeout=5m crd/addonclasses.addons.drycc.dev

# Serve the packaged chart from an OCI registry owned by this cluster. The
# plaintext listener is reachable only through the temporary port-forward and
# in-cluster Service; no external registry or publication endpoint is used.
kubectl --context "$context" apply -f - <<'YAML' >/dev/null
apiVersion: v1
kind: Namespace
metadata:
  name: addons-e2e
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: chart-registry
  namespace: addons-e2e
spec:
  replicas: 1
  selector:
    matchLabels:
      app: chart-registry
  template:
    metadata:
      labels:
        app: chart-registry
    spec:
      containers:
        - name: registry
          image: docker.io/library/registry:2
          ports:
            - containerPort: 5000
---
apiVersion: v1
kind: Service
metadata:
  name: chart-registry
  namespace: addons-e2e
spec:
  selector:
    app: chart-registry
  ports:
    - port: 5000
      targetPort: 5000
YAML
kubectl --context "$context" wait --for=condition=Available \
  --timeout=5m -n "$registry_namespace" deployment/chart-registry
host_port="$(python3 - <<'PY'
import socket
with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    print(listener.getsockname()[1])
PY
)"
kubectl --context "$context" port-forward -n "$registry_namespace" \
  "service/chart-registry" "$host_port:5000" >"$tmpdir/port-forward.log" 2>&1 &
port_forward_pid=$!
python3 - "$host_port" <<'PY'
import socket
import sys
import time
port = int(sys.argv[1])
deadline = time.monotonic() + 30
while True:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            break
    except OSError:
        if time.monotonic() >= deadline:
            raise
        time.sleep(0.2)
PY

make build >>"$tmpdir/helm.log" 2>&1
helm push "_dist/provider-helm-0.1.1.tgz" \
  "oci://127.0.0.1:$host_port/drycc-addons/charts-testing" --plain-http \
  >>"$tmpdir/helm.log" 2>&1
cat >"$tmpdir/catalog-values.yaml" <<YAML
addon: ""
instance: {}
repository: oci://chart-registry.$registry_namespace.svc:5000/drycc-addons/charts-testing
plainHTTP: true
YAML
helm --kube-context "$context" upgrade --install "$catalog_release" \
  _dist/provider-helm-0.1.1.tgz --namespace "$system_namespace" --create-namespace \
  --values "$tmpdir/catalog-values.yaml" --wait --timeout 5m >>"$tmpdir/helm.log" 2>&1
kubectl --context "$context" wait --for=condition=Established \
  --timeout=5m crd/generic.addons.drycc.dev
kubectl --context "$context" wait --for=condition=Established \
  --timeout=5m crd/valkey.addons.drycc.dev

echo "API and provider-helm catalog are installed"
for attempt in 1 2 3 4 5; do
  if helm pull valkey-operator --repo https://valkey.io/valkey-helm/ \
      --version "$operator_version" --destination "$tmpdir" >>"$tmpdir/helm.log" 2>&1; then
    break
  fi
  [[ "$attempt" -lt 5 ]] || exit 1
done
helm --kube-context "$context" upgrade --install valkey-operator \
  "$tmpdir/valkey-operator-$operator_version.tgz" \
  --namespace valkey-system --create-namespace --wait --timeout 10m \
  >>"$tmpdir/helm.log" 2>&1
kubectl --context "$context" wait --for=condition=Established \
  --timeout=5m crd/valkeyclusters.valkey.io
kubectl --context "$context" create namespace "$app_namespace"

kubectl --context "$context" get addonclass/generic -o json >"$tmpdir/generic-class.json"
python3 - "$tmpdir/generic-class.json" "$app_namespace" <<'PY' >"$tmpdir/generic-xr.yaml"
import json
import sys
with open(sys.argv[1], encoding="utf-8") as stream:
    addon_class = json.load(stream)
plan = next(plan for plan in addon_class["spec"]["plans"] if plan["name"] == "micro")
resource = {
    "apiVersion": "addons.drycc.dev/v1",
    "kind": "Generic",
    "metadata": {"name": "generic-sample", "namespace": sys.argv[2]},
    "spec": {
        "defaults": plan["defaults"],
        "parameters": {
            "image": {"repository": "docker.io/valkey/valkey", "tag": "8-alpine"},
            "replicas": 1,
            "env": {"LOG_LEVEL": "info"},
            "ports": [{"containerPort": 6379, "name": "valkey", "protocol": "TCP"}],
            "service": {"ports": [{"port": 6379, "targetPort": 6379, "name": "valkey", "protocol": "TCP"}]},
        },
        "overrides": plan["overrides"],
    },
}
json.dump(resource, sys.stdout)
PY
valkey_image=docker.io/valkey/valkey:8-alpine
podman pull "$valkey_image"
podman save --format docker-archive -o "$tmpdir/valkey-image.tar" \
  "$valkey_image"
kind load image-archive "$tmpdir/valkey-image.tar" --name "$cluster_name" >/dev/null
kubectl --context "$context" apply -f "$tmpdir/generic-xr.yaml" >/dev/null
kubectl --context "$context" wait --for=condition=Ready --timeout="$xr_ready_timeout" \
  -n "$app_namespace" generic.addons.drycc.dev/generic-sample
kubectl --context "$context" rollout status --timeout=5m \
  -n "$app_namespace" statefulset/generic-sample-generic

kubectl --context "$context" get releases.helm.m.crossplane.io/generic-sample \
  -n "$app_namespace" -o json >"$tmpdir/generic-release.json"
kubectl --context "$context" get secret/generic-sample-connection \
  -n "$app_namespace" -o json >"$tmpdir/generic-secret.json"
kubectl --context "$context" get generic.addons.drycc.dev/generic-sample \
  -n "$app_namespace" -o json >"$tmpdir/generic-status.json"
python3 - "$tmpdir/generic-release.json" "$tmpdir/generic-secret.json" "$tmpdir/generic-status.json" <<'PY'
import base64
import json
import sys
with open(sys.argv[1], encoding="utf-8") as stream:
    release = json.load(stream)
with open(sys.argv[2], encoding="utf-8") as stream:
    secret = json.load(stream)
with open(sys.argv[3], encoding="utf-8") as stream:
    xr = json.load(stream)
provider = release["spec"]["forProvider"]
chart = provider["chart"]
assert chart["name"] == "provider-helm", chart
assert chart["repository"] == "oci://chart-registry.addons-e2e.svc:5000/drycc-addons/charts-testing", chart
assert chart["version"] == "0.1.1", chart
assert provider["values"]["addon"] == "generic"
assert set(provider["values"]) == {"addon", "instance"}
values = provider["values"]["instance"]
assert values["replicas"] == 1, values
assert values["resources"]["limits"]["cpu"] == "250m", values
assert values["resources"]["requests"]["memory"] == "256Mi", values
assert release["status"]["atProvider"]["state"] == "deployed", release["status"]
assert xr["status"]["connectionSecretName"] == "generic-sample-connection"
data = {key: base64.b64decode(value).decode() for key, value in secret["data"].items()}
assert data == {
    "host": "generic-sample-generic.addon-fixtures.svc",
    "port": "6379",
    "containerPort": "6379",
}, data
PY

echo "Generic creation, merge precedence, readiness, and connection passed"
kubectl --context "$context" patch generic.addons.drycc.dev/generic-sample \
  -n "$app_namespace" --type merge --patch '{"spec":{"parameters":{"replicas":2}}}' >/dev/null
kubectl --context "$context" wait --for=jsonpath='{.spec.forProvider.values.instance.replicas}'=2 \
  --timeout=5m -n "$app_namespace" releases.helm.m.crossplane.io/generic-sample
kubectl --context "$context" rollout status --timeout=5m \
  -n "$app_namespace" statefulset/generic-sample-generic

kubectl --context "$context" get addonclass/valkey -o json >"$tmpdir/valkey-class.json"
python3 - "$tmpdir/valkey-class.json" "$app_namespace" <<'PY' >"$tmpdir/valkey-xr.yaml"
import json
import sys
with open(sys.argv[1], encoding="utf-8") as stream:
    addon_class = json.load(stream)
plan = next(plan for plan in addon_class["spec"]["plans"] if plan["name"] == "small")
resource = {
    "apiVersion": "addons.drycc.dev/v1",
    "kind": "Valkey",
    "metadata": {"name": "valkey-sample", "namespace": sys.argv[2]},
    "spec": {
        "defaults": plan["defaults"],
        "parameters": {
            "config": {"maxmemory-policy": "allkeys-lru"},
            "tls": {"enabled": False},
            "users": [],
        },
        "overrides": plan["overrides"],
    },
}
json.dump(resource, sys.stdout)
PY
kubectl --context "$context" apply -f "$tmpdir/valkey-xr.yaml" >/dev/null
kubectl --context "$context" wait --for=condition=Ready --timeout="$xr_ready_timeout" \
  -n "$app_namespace" valkey.addons.drycc.dev/valkey-sample
kubectl --context "$context" wait --for=condition=Ready --timeout=10m \
  -n "$app_namespace" valkeycluster/valkey-sample
kubectl --context "$context" get secret/valkey-sample-connection \
  -n "$app_namespace" -o json >"$tmpdir/valkey-secret.json"
python3 - "$tmpdir/valkey-secret.json" <<'PY'
import base64
import json
import sys
with open(sys.argv[1], encoding="utf-8") as stream:
    secret = json.load(stream)
data = {key: base64.b64decode(value).decode() for key, value in secret["data"].items()}
assert data == {"host": "valkey-sample.addon-fixtures.svc", "port": "6379"}, data
PY

replica_pod=$(python3 - "$context" <<'PY'
import json
import subprocess
import sys
import time
context = sys.argv[1]
deadline = time.monotonic() + 240
while True:
    output = subprocess.check_output([
        "kubectl", "--context", context, "get", "valkeynodes",
        "-n", "addon-fixtures", "-o", "json",
    ], text=True)
    nodes = json.loads(output)["items"]
    replica = next(
        (node for node in nodes if node["status"].get("role") == "replica"),
        None,
    )
    if replica is not None:
        print(replica["status"]["podName"])
        break
    if time.monotonic() >= deadline:
        raise SystemExit("no Valkey replica became ready before the deadline")
    time.sleep(2)
PY
)
service_host=valkey-sample.addon-fixtures.svc
kubectl --context "$context" exec -n "$app_namespace" "$replica_pod" -c server -- \
  valkey-cli -c -h "$service_host" -p 6379 SET drycc-ha-before before-value
kubectl --context "$context" exec -n "$app_namespace" "$replica_pod" -c server -- \
  valkey-cli --no-auth-warning CLUSTER FAILOVER
python3 - "$context" "$replica_pod" <<'PY'
import json
import subprocess
import sys
import time
context, replica_pod = sys.argv[1:]
deadline = time.monotonic() + 240
while True:
    output = subprocess.check_output([
        "kubectl", "--context", context, "get", "valkeynodes",
        "-n", "addon-fixtures", "-o", "json",
    ], text=True)
    nodes = json.loads(output)["items"]
    roles = {node["status"]["podName"]: node["status"]["role"] for node in nodes}
    if roles.get(replica_pod) == "primary":
        print("Controlled Valkey Cluster failover confirmed:", roles)
        break
    if time.monotonic() >= deadline:
        raise SystemExit(f"Valkey primary did not move: {roles}")
    time.sleep(2)
PY
kubectl --context "$context" exec -n "$app_namespace" "$replica_pod" -c server -- \
  valkey-cli -c -h "$service_host" -p 6379 SET drycc-ha-after after-value
kubectl --context "$context" exec -n "$app_namespace" "$replica_pod" -c server -- \
  valkey-cli -c -h "$service_host" -p 6379 GET drycc-ha-after
kubectl --context "$context" exec -n "$app_namespace" "$replica_pod" -c server -- \
  valkey-cli -c -h "$service_host" -p 6379 GET drycc-ha-before
kubectl --context "$context" wait --for=condition=Ready --timeout=5m \
  -n "$app_namespace" valkeycluster/valkey-sample

echo "Generic update and Valkey creation/readiness/connection/failover passed"
kubectl --context "$context" patch valkey.addons.drycc.dev/valkey-sample \
  -n "$app_namespace" --type merge \
  --patch '{"spec":{"parameters":{"config":{"maxmemory-policy":"noeviction"}}}}' >/dev/null
kubectl --context "$context" wait --for=jsonpath='{.spec.config.maxmemory-policy}'=noeviction \
  --timeout=5m -n "$app_namespace" valkeycluster/valkey-sample
kubectl --context "$context" wait --for=condition=Ready --timeout=10m \
  -n "$app_namespace" valkeycluster/valkey-sample

{
  make build CHART_VERSION=0.1.0-testing.42
  helm push "_dist/provider-helm-0.1.0-testing.42.tgz" \
    "oci://127.0.0.1:$host_port/drycc-addons/charts-testing" --plain-http
} >>"$tmpdir/helm.log" 2>&1
helm --kube-context "$context" upgrade "$catalog_release" \
  _dist/provider-helm-0.1.0-testing.42.tgz --namespace "$system_namespace" \
  --values "$tmpdir/catalog-values.yaml" --wait --timeout 5m >>"$tmpdir/helm.log" 2>&1
for release in generic-sample valkey-sample; do
  kubectl --context "$context" wait \
    --for=jsonpath='{.spec.forProvider.chart.version}'=0.1.0-testing.42 \
    --timeout=5m -n "$app_namespace" "releases.helm.m.crossplane.io/$release"
  kubectl --context "$context" wait --for=jsonpath='{.status.atProvider.state}'=deployed \
    --timeout=10m -n "$app_namespace" "releases.helm.m.crossplane.io/$release"
done

echo "Valkey parameter update and catalog/provider upgrade passed"
kubectl --context "$context" delete generic.addons.drycc.dev/generic-sample \
  -n "$app_namespace" --wait=true --timeout=5m >/dev/null
kubectl --context "$context" delete valkey.addons.drycc.dev/valkey-sample \
  -n "$app_namespace" --wait=true --timeout=5m >/dev/null
for release in generic-sample valkey-sample; do
  kubectl --context "$context" wait --for=delete --timeout=5m \
    -n "$app_namespace" "releases.helm.m.crossplane.io/$release" >/dev/null 2>&1 || true
  if kubectl --context "$context" get "releases.helm.m.crossplane.io/$release" \
      -n "$app_namespace" >/dev/null 2>&1; then
    echo "$release still exists after XR deletion" >&2
    exit 1
  fi
  if kubectl --context "$context" get "secret/$release-connection" \
      -n "$app_namespace" >/dev/null 2>&1; then
    echo "$release connection Secret still exists after deletion" >&2
    exit 1
  fi
done
if kubectl --context "$context" get statefulset/generic-sample-generic \
    -n "$app_namespace" >/dev/null 2>&1; then
  echo "generic StatefulSet still exists after deletion" >&2
  exit 1
fi
if kubectl --context "$context" get valkeycluster/valkey-sample \
    -n "$app_namespace" >/dev/null 2>&1; then
  echo "ValkeyCluster still exists after deletion" >&2
  exit 1
fi

echo "Provider-helm kind E2E passed: ordered install, generic and valkey lifecycles, plan merge, updates, connections, upgrade, and deletion"
