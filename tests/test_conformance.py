import unittest

import yaml

from chart_harness import (
    CHART,
    ROOT,
    conformance,
    development_render,
    development_template,
    documents,
    one,
    template,
    validation_errors,
)


class ConformanceTest(unittest.TestCase):
    def test_development_instance_fixtures_render_declared_specs(self):
        for addon in ("native-addon", "operator-addon"):
            template_root = ROOT / "templates" / addon
            values = yaml.safe_load(
                (template_root / "fixtures" / "instance-values.yaml").read_text(encoding="utf-8")
            )
            class_root = next((template_root / "files").iterdir())
            schema = yaml.safe_load((class_root / "schema.yaml").read_text(encoding="utf-8"))
            with self.subTest(addon=addon):
                self.assertEqual(validation_errors(schema, values["instance"]), [])
                resources = development_render(addon, values)
                self.assertEqual(
                    {item["metadata"]["namespace"] for item in resources},
                    {"application"},
                )
                if addon == "native-addon":
                    self.assertEqual(
                        {item["kind"] for item in resources},
                        {"StatefulSet", "Service", "Secret"},
                    )
                    workload = one(resources, "StatefulSet", "sample")
                    self.assertEqual(workload["spec"]["replicas"], 1)
                    self.assertEqual(workload["spec"]["serviceName"], "sample")
                    container = workload["spec"]["template"]["spec"]["containers"][0]
                    self.assertEqual(container["image"], "docker.io/library/nginx:stable-alpine")
                    self.assertEqual(container.get("env"), [{"name": "LOG_LEVEL", "value": "info"}])
                    service = one(resources, "Service", "sample")
                    self.assertEqual(service["spec"]["type"], "ClusterIP")
                    self.assertEqual(
                        service["spec"]["ports"],
                        [{"port": 8080, "targetPort": 8080}],
                    )
                    secret = one(resources, "Secret", "sample-connection")
                    self.assertEqual(secret["stringData"], {
                        "host": "sample.application.svc",
                        "port": "8080",
                    })
                else:
                    self.assertEqual({item["kind"] for item in resources}, {"ExampleCluster", "Secret"})
                    cluster = one(resources, "ExampleCluster", "sample")
                    self.assertEqual(cluster["spec"], {
                        "replicas": 1,
                        "workloadType": "StatefulSet",
                        "config": {"maxmemory-policy": "allkeys-lru"},
                    })
                    self.assertNotIn("tls", schema)
                    self.assertNotIn("tls", values["instance"])
                    plans = yaml.safe_load((class_root / "plans.yaml").read_text(encoding="utf-8"))
                    for plan in plans:
                        self.assertFalse(any(
                            path == "tls" or path.startswith("tls.")
                            for path in plan["allowCreate"] + plan["allowUpdate"]
                        ))
                    secret = one(resources, "Secret", "sample-connection")
                    self.assertEqual(secret["stringData"], {
                        "host": "sample.application.svc",
                        "port": "6379",
                    })

    def test_native_development_image_is_restricted_by_schema(self):
        values = yaml.safe_load(
            (ROOT / "tests" / "fixtures" / "native-addon" / "adversarial-image.yaml")
            .read_text(encoding="utf-8")
        )
        schema = yaml.safe_load(
            (ROOT / "templates" / "native-addon" / "files" / "nativeaddon" / "schema.yaml")
            .read_text(encoding="utf-8")
        )
        paths = {
            ".".join(str(part) for part in error.absolute_path)
            for error in validation_errors(schema, values["instance"])
        }
        self.assertTrue({"image.repository", "image.tag"}.issubset(paths), paths)

    def test_native_development_image_cannot_inject_documents(self):
        fixture = ROOT / "tests" / "fixtures" / "native-addon" / "adversarial-image.yaml"
        values = yaml.safe_load(fixture.read_text(encoding="utf-8"))
        result = development_template("native-addon", values)
        self.assertEqual(result.returncode, 0, result.stderr)
        resources = documents(result)
        self.assertEqual(len(resources), 3)
        self.assertEqual({item["kind"] for item in resources}, {"StatefulSet", "Service", "Secret"})
        self.assertEqual({item["metadata"]["namespace"] for item in resources}, {"application"})
        self.assertEqual(
            {item["metadata"]["name"] for item in resources},
            {"sample", "sample-connection"},
        )
        workload = one(resources, "StatefulSet", "sample")
        container = workload["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(
            container["image"],
            f"{values['instance']['image']['repository']}:{values['instance']['image']['tag']}",
        )

    def test_provider_sources_and_rendered_catalog_conform(self):
        sources = conformance(
            "sources",
            "--provider",
            f"provider-helm={CHART / 'files'}",
        )
        self.assertEqual(sources.returncode, 0, sources.stderr)
        self.assertIn("source conformance passed: provider-helm (2 classes)", sources.stdout)

        rendered = template({"addon": ""})
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        manifests = conformance("manifests", "--manifest", "-", stdin=rendered.stdout)
        self.assertEqual(manifests.returncode, 0, manifests.stderr)
        self.assertIn("manifest conformance passed: 6 resources", manifests.stdout)

    def test_development_template_valid_and_invalid_fixtures(self):
        for addon in ("native-addon", "operator-addon"):
            template_root = ROOT / "templates" / addon
            with self.subTest(addon=addon, fixture="valid"):
                result = conformance(
                    "sources",
                    "--provider",
                    f"{addon}={template_root / 'files'}",
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("1 class", result.stdout)
            with self.subTest(addon=addon, fixture="invalid-reserved-dispatch"):
                result = conformance(
                    "sources",
                    "--provider",
                    f"{addon}={template_root / 'fixtures' / 'invalid-reserved-dispatch'}",
                )
                self.assertEqual(result.returncode, 1)
                self.assertIn("reserved dispatch value", result.stderr)
            with self.subTest(addon=addon, fixture="invalid-unbounded-map"):
                result = conformance(
                    "sources",
                    "--provider",
                    f"{addon}={template_root / 'fixtures' / 'invalid-unbounded-map'}",
                )
                self.assertEqual(result.returncode, 1)
                self.assertIn("open maps require one", result.stderr)


if __name__ == "__main__":
    unittest.main()
