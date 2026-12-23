import unittest

from chart_harness import CHART, ROOT, conformance, template


class ConformanceTest(unittest.TestCase):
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
