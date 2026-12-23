import unittest

from chart_harness import by_kind, load_class, merge_instance, one, render, template


CATALOG_KINDS = {
    "AddonClass",
    "ClusterProviderConfig",
    "ClusterRole",
    "ClusterRoleBinding",
    "CompositeResourceDefinition",
    "Composition",
}
FORBIDDEN_INSTANCE_KINDS = CATALOG_KINDS | {
    "CustomResourceDefinition",
    "Deployment",
    "Provider",
    "ProviderConfig",
    "Role",
    "RoleBinding",
}


class CatalogRenderTest(unittest.TestCase):
    def test_default_catalog_renders_two_classes_and_no_workloads(self):
        resources = render()
        self.assertEqual(set(by_kind(resources, "AddonClass")[0]["spec"]["targetResource"]), {
            "apiVersion", "kind", "plural"
        })
        self.assertEqual(
            {item["metadata"]["name"] for item in by_kind(resources, "AddonClass")},
            {"generic", "valkey"},
        )
        self.assertEqual(len(by_kind(resources, "CompositeResourceDefinition")), 2)
        self.assertEqual(len(by_kind(resources, "Composition")), 2)
        self.assertEqual(len(by_kind(resources, "ClusterProviderConfig")), 1)
        self.assertEqual(len(by_kind(resources, "ClusterRole")), 1)
        self.assertEqual(len(by_kind(resources, "ClusterRoleBinding")), 1)
        self.assertTrue({item["kind"] for item in resources}.issubset(CATALOG_KINDS))
        self.assertFalse(by_kind(resources, "CustomResourceDefinition"))
        self.assertFalse(by_kind(resources, "StatefulSet"))
        self.assertFalse(by_kind(resources, "ValkeyCluster"))

    def test_class_xrd_and_composition_identities_match(self):
        resources = render({"addon": ""})
        classes = {item["metadata"]["name"]: item for item in by_kind(resources, "AddonClass")}
        compositions = {
            item["spec"]["compositeTypeRef"]["kind"]: item
            for item in by_kind(resources, "Composition")
        }
        for addon, kind, plural in (("generic", "Generic", "generic"), ("valkey", "Valkey", "valkey")):
            with self.subTest(addon=addon):
                target = classes[addon]["spec"]["targetResource"]
                self.assertEqual(target, {
                    "apiVersion": "addons.drycc.cc/v1",
                    "kind": kind,
                    "plural": plural,
                })
                xrd = one(resources, "CompositeResourceDefinition", f"{plural}.addons.drycc.cc")
                self.assertEqual(xrd["spec"]["scope"], "Namespaced")
                self.assertEqual(xrd["spec"]["names"], {"kind": kind, "plural": plural})
                composition_name = compositions[kind]["metadata"]["name"]
                self.assertEqual(xrd["spec"]["defaultCompositionRef"]["name"], composition_name)
                self.assertEqual(compositions[kind]["spec"]["compositeTypeRef"]["apiVersion"], "addons.drycc.cc/v1")

    def test_compositions_use_the_unified_chart_and_reserved_merge_order(self):
        repository = "oci://registry.example/drycc-addons/charts"
        resources = render({"repository": repository, "plainHTTP": True})
        chart_version = "0.1.0"
        for addon, kind in (("generic", "Generic"), ("valkey", "Valkey")):
            with self.subTest(addon=addon):
                composition = next(
                    item for item in by_kind(resources, "Composition")
                    if item["spec"]["compositeTypeRef"]["kind"] == kind
                )
                release = composition["spec"]["pipeline"][0]["input"]["resources"][0]
                provider = release["base"]["spec"]["forProvider"]
                self.assertEqual(provider["chart"], {
                    "name": "provider-helm",
                    "repository": repository,
                    "version": chart_version,
                })
                self.assertEqual(provider["values"], {"addon": addon, "instance": {}})
                self.assertTrue(provider["wait"])
                self.assertTrue(provider.get("skipCreateNamespace"))
                self.assertTrue(provider["plainHTTP"])
                patches = release["patches"]
                self.assertIn({
                    "type": "FromCompositeFieldPath",
                    "fromFieldPath": "metadata.namespace",
                    "toFieldPath": "spec.forProvider.namespace",
                }, patches)
                merge_patches = [
                    patch for patch in patches
                    if patch.get("fromFieldPath") in {"spec.defaults", "spec.parameters", "spec.overrides"}
                ]
                self.assertEqual(
                    [patch["fromFieldPath"] for patch in merge_patches],
                    ["spec.defaults", "spec.parameters", "spec.overrides"],
                )
                self.assertEqual(
                    [patch["toFieldPath"] for patch in merge_patches],
                    ["spec.forProvider.values.instance"] * 3,
                )
                self.assertTrue(all(
                    patch["policy"]["toFieldPath"] == "ForceMergeObjects"
                    for patch in merge_patches
                ))
                status_patch = next(
                    patch for patch in patches
                    if patch.get("toFieldPath") == "status.connectionSecretName"
                )
                self.assertEqual(status_patch["transforms"][0]["string"]["fmt"], "%s-connection")

    def test_catalog_rbac_is_limited_to_rendered_instance_resources(self):
        resources = render(namespace="crossplane-system")
        role = one(resources, "ClusterRole")
        expected_resources = {
            ("apps", "statefulsets"),
            ("", "secrets"),
            ("", "services"),
            ("valkey.io", "valkeyclusters"),
        }
        actual_resources = {
            (rule["apiGroups"][0], resource)
            for rule in role["rules"]
            for resource in rule["resources"]
        }
        self.assertEqual(actual_resources, expected_resources)
        for rule in role["rules"]:
            self.assertNotIn("*", rule["apiGroups"])
            self.assertNotIn("*", rule["resources"])
            self.assertNotIn("*", rule["verbs"])
        binding = one(resources, "ClusterRoleBinding")
        self.assertEqual(binding["roleRef"]["name"], role["metadata"]["name"])
        self.assertNotEqual(binding["roleRef"]["name"], "cluster-admin")
        self.assertEqual(binding["subjects"], [{
            "kind": "ServiceAccount",
            "name": "provider-helm",
            "namespace": "crossplane-system",
        }])

    def test_xrd_parameters_are_bounded_and_open_maps_use_cel(self):
        resources = render()
        for xrd in by_kind(resources, "CompositeResourceDefinition"):
            with self.subTest(xrd=xrd["metadata"]["name"]):
                schema = xrd["spec"]["versions"][0]["schema"]["openAPIV3Schema"]
                parameters = schema["properties"]["spec"]["properties"]["parameters"]
                self.assertNotIn("additionalProperties", parameters)
                self.assertEqual(parameters["maxProperties"], len(parameters["properties"]))
                for map_name in ({"env"} if "generic" in xrd["metadata"]["name"] else {"config"}):
                    open_map = parameters["properties"][map_name]
                    self.assertEqual(open_map["x-kubernetes-validations"], [{
                        "rule": "self.all(key, key.size() <= 63)",
                        "message": "map keys must be at most 63 characters",
                    }])


class InstanceRenderTest(unittest.TestCase):
    def generic_values(self):
        return {
            "addon": "generic",
            "instance": {
                "image": {"repository": "docker.io/valkey/valkey", "tag": "8-alpine"},
                "replicas": 2,
                "env": {"LOG_LEVEL": "info"},
                "ports": [{"containerPort": 6379, "name": "valkey", "protocol": "TCP"}],
                "service": {
                    "enabled": True,
                    "type": "ClusterIP",
                    "ports": [{"port": 6379, "targetPort": 6379, "name": "valkey", "protocol": "TCP"}],
                },
                "resources": {"limits": {"cpu": "250m", "memory": "512Mi"}},
                "persistence": {"enabled": False},
            },
        }

    def test_generic_renders_only_namespaced_workload_service_and_connection(self):
        resources = render(self.generic_values(), namespace="application")
        self.assertEqual({item["kind"] for item in resources}, {"StatefulSet", "Service", "Secret"})
        self.assertFalse({item["kind"] for item in resources} & FORBIDDEN_INSTANCE_KINDS)
        workload = one(resources, "StatefulSet", "sample-generic")
        self.assertEqual(workload["metadata"]["namespace"], "application")
        self.assertEqual(workload["spec"]["replicas"], 2)
        container = workload["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(container["image"], "docker.io/valkey/valkey:8-alpine")
        self.assertEqual(container["env"], [{"name": "LOG_LEVEL", "value": "info"}])
        self.assertEqual(container["resources"]["limits"]["cpu"], "250m")
        secret = one(resources, "Secret", "sample-connection")
        self.assertEqual(secret["metadata"]["namespace"], "application")
        self.assertEqual(secret["stringData"], {
            "host": "sample-generic.application.svc",
            "port": "6379",
            "containerPort": "6379",
        })

    def test_valkey_renders_only_cr_and_connection_without_catalog_or_operator(self):
        resources = render({
            "addon": "valkey",
            "instance": {
                "shards": 1,
                "replicas": 0,
                "workloadType": "StatefulSet",
                "persistence": {"enabled": False},
                "exporter": {"enabled": False},
                "config": {"maxmemory-policy": "allkeys-lru"},
                "tls": {"enabled": False},
                "users": [],
            },
        })
        self.assertEqual({item["kind"] for item in resources}, {"ValkeyCluster", "Secret"})
        self.assertFalse({item["kind"] for item in resources} & FORBIDDEN_INSTANCE_KINDS)
        cluster = one(resources, "ValkeyCluster", "sample")
        self.assertEqual(cluster["metadata"]["namespace"], "application")
        self.assertEqual(cluster["spec"]["config"], {"maxmemory-policy": "allkeys-lru"})
        secret = one(resources, "Secret", "sample-connection")
        self.assertEqual(secret["metadata"]["namespace"], "application")
        self.assertEqual(secret["stringData"]["host"], "valkey-sample.application.svc")
        self.assertEqual(secret["stringData"]["port"], "6379")
        self.assertNotIn("password", secret["stringData"])

    def test_every_declared_plan_and_addon_fixture_renders(self):
        for addon in ("generic", "valkey"):
            declaration = load_class(addon)
            for plan in declaration["plans"]:
                with self.subTest(addon=addon, plan=plan["name"]):
                    if addon == "generic":
                        parameters = self.generic_values()["instance"]
                        parameters = {
                            key: value for key, value in parameters.items()
                            if key in {"image", "ports", "service", "replicas", "env"}
                        }
                    else:
                        parameters = {
                            "config": {"maxmemory-policy": "allkeys-lru"},
                            "tls": {"enabled": False},
                            "users": [],
                        }
                    resources = render({
                        "addon": addon,
                        "instance": merge_instance(plan, parameters),
                    })
                    self.assertTrue(resources)

    def test_unsupported_addon_and_non_object_instance_fail(self):
        unsupported = template({"addon": "missing"})
        self.assertNotEqual(unsupported.returncode, 0)
        self.assertIn("unsupported addon", unsupported.stderr)
        invalid = template({"addon": "generic", "instance": ["not", "a", "map"]})
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn("instance must be an object", invalid.stderr)


if __name__ == "__main__":
    unittest.main()
