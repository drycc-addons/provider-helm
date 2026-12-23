import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BuildContractTest(unittest.TestCase):
    def test_dev_tooling_uses_latest_without_codename(self):
        dockerfile = (ROOT / "Dockerfile.test").read_text(encoding="utf-8")
        self.assertIn("FROM ${DEV_REGISTRY}/drycc/python-dev:latest", dockerfile)
        self.assertNotIn("CODENAME", dockerfile)

        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn(
            "TEST_IMAGE := $(DEV_REGISTRY)/drycc/provider-helm-test:latest",
            makefile,
        )
        self.assertNotIn("CODENAME", makefile)

        for name in ("test-linux.yml", "e2e-linux.yml"):
            pipeline = (ROOT / ".woodpecker" / name).read_text(encoding="utf-8")
            self.assertNotIn("CODENAME", pipeline, name)

        e2e = (ROOT / "_tests" / "provider-helm-e2e.sh").read_text(encoding="utf-8")
        self.assertNotIn("CODENAME", e2e)

    def test_source_steps_use_fully_qualified_git_image(self):
        for name in ("test-linux.yml", "e2e-linux.yml"):
            pipeline = (ROOT / ".woodpecker" / name).read_text(encoding="utf-8")
            self.assertIn("image: docker.io/alpine/git:latest", pipeline, name)
            self.assertNotIn("image: alpine/git", pipeline, name)
