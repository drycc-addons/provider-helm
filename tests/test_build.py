import unittest
from pathlib import Path

import yaml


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

    def test_source_steps_use_exec_agent_shell(self):
        for name in ("test-linux.yml", "e2e-linux.yml"):
            pipeline = (ROOT / ".woodpecker" / name).read_text(encoding="utf-8")
            self.assertIn("image: bash", pipeline, name)
            self.assertNotIn("alpine/git", pipeline, name)

    def test_all_steps_have_event_filters(self):
        events = ["pull_request", "push", "tag", "cron"]
        for name in ("test-linux.yml", "e2e-linux.yml"):
            pipeline = yaml.safe_load(
                (ROOT / ".woodpecker" / name).read_text(encoding="utf-8")
            )
            for step in pipeline["steps"]:
                with self.subTest(pipeline=name, step=step["name"]):
                    self.assertEqual(step.get("when", {}).get("event"), events)


class PublicationContractTest(unittest.TestCase):
    def test_publication_uses_drycc_inline_commands(self):
        pipeline = yaml.safe_load(
            (ROOT / ".woodpecker" / "publish.yml").read_text(encoding="utf-8")
        )
        self.assertEqual(
            pipeline["steps"][0]["commands"],
            [
                "export VERSION=$(sed 's#v##' <<< $CI_COMMIT_TAG)",
                "export CHART_VERSION=$([ -z $CI_COMMIT_TAG ] && echo 1.0.0 || echo $VERSION)",
                "make build CHART_VERSION=$CHART_VERSION",
                "echo $CONTAINER_PASSWORD | helm registry login $DRYCC_REGISTRY "
                "-u $CONTAINER_USERNAME --password-stdin",
                "helm push _dist/${CI_REPO_NAME}-$CHART_VERSION.tgz "
                "oci://$DRYCC_REGISTRY/$CI_REPO_OWNER/"
                "$([ -z $CI_COMMIT_TAG ] && echo charts-testing || echo charts)",
            ],
        )
        self.assertFalse((ROOT / "_scripts" / "publish.sh").exists())
