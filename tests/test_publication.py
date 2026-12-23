import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "_scripts" / "publish.sh"

FAKE_HELM = r"""#!/bin/sh
set -eu
printf '%s\n' "$*" >>"$FAKE_HELM_LOG"
if [ "$1" = show ] && [ "$2" = chart ]; then
  if [ "$3" = charts/provider-helm ]; then
    printf 'name: provider-helm\nversion: 0.1.0\n'
    exit 0
  fi
  if [ -f "$FAKE_REGISTRY_STATE" ] && grep -Fqx "$3" "$FAKE_REGISTRY_STATE"; then
    printf 'name: provider-helm\nversion: 0.1.0\n'
    exit 0
  fi
  printf '%s\n' "${FAKE_HELM_LOOKUP_ERROR:-MANIFEST_UNKNOWN: manifest unknown}" >&2
  exit 1
fi
if [ "$1" = package ]; then
  shift
  chart=$1
  shift
  version=
  destination=
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --version) version=$2; shift 2 ;;
      --destination) destination=$2; shift 2 ;;
      *) shift ;;
    esac
  done
  test "$chart" = charts/provider-helm
  mkdir -p "$destination"
  : >"$destination/provider-helm-$version.tgz"
  exit 0
fi
if [ "$1" = registry ] && [ "$2" = login ]; then
  cat >/dev/null
  exit 0
fi
if [ "$1" = push ]; then
  test -f "$2"
  filename=${2##*/}
  version=${filename#provider-helm-}
  version=${version%.tgz}
  printf '%s/provider-helm:%s\n' "$3" "$version" >>"$FAKE_REGISTRY_STATE"
  exit 0
fi
printf 'unexpected fake helm invocation: %s\n' "$*" >&2
exit 2
"""


def source_dist_snapshot():
    source_dist = ROOT / "_dist"
    if not source_dist.exists():
        return {}
    return {
        str(path.relative_to(source_dist)): path.read_bytes()
        for path in source_dist.rglob("*")
        if path.is_file()
    }


class PublicationTest(unittest.TestCase):
    def run_publication(self, root, tag, extra_environment=None):
        fake_bin = root / "bin"
        fake_bin.mkdir(exist_ok=True)
        fake_helm = fake_bin / "helm"
        if not fake_helm.exists():
            fake_helm.write_text(FAKE_HELM, encoding="utf-8")
            fake_helm.chmod(0o755)
        fake_make = fake_bin / "make"
        if not fake_make.exists():
            fake_make.write_text(
                "#!/bin/sh\nset -eu\nprintf '%s\\n' \"$*\" >>\"$FAKE_MAKE_LOG\"\n"
                "test \"$1\" = build\n"
                "exec helm package charts/provider-helm --version \"${2#CHART_VERSION=}\" "
                "--destination _dist\n",
                encoding="utf-8",
            )
            fake_make.chmod(0o755)
        environment = {
            **os.environ,
            "PATH": f"{fake_bin}:{os.environ['PATH']}",
            "HOME": str(root),
            "FAKE_HELM_LOG": str(root / "helm.log"),
            "FAKE_MAKE_LOG": str(root / "make.log"),
            "FAKE_REGISTRY_STATE": str(root / "registry-state"),
            "DRYCC_REGISTRY": "registry.invalid",
            "CI_REPO_OWNER": "drycc-addons",
            "CI_COMMIT_TAG": tag,
            "CI_PIPELINE_NUMBER": "42",
            "CONTAINER_USERNAME": "test-user",
            "CONTAINER_PASSWORD": "test-password",
        }
        if extra_environment:
            environment.update(extra_environment)
        return subprocess.run(
            ["bash", str(SCRIPT)],
            cwd=root,
            env=environment,
            capture_output=True,
            text=True,
        )

    def test_testing_and_stable_publication_refuse_to_overwrite_on_rerun(self):
        for name, tag, channel, version in (
            ("testing", "", "charts-testing", "0.1.0-testing.42"),
            ("stable", "v0.1.0", "charts", "0.1.0"),
        ):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                first = self.run_publication(root, tag)
                self.assertEqual(first.returncode, 0, first.stderr)
                second = self.run_publication(root, tag)
                self.assertEqual(second.returncode, 1)
                self.assertIn("already exists", second.stderr)
                log = (root / "helm.log").read_text(encoding="utf-8").splitlines()
                self.assertEqual(len([line for line in log if line.startswith("push ")]), 1)
                self.assertEqual(
                    len([line for line in log if line.startswith("package ")]), 1
                )
                self.assertEqual(
                    len([line for line in log if line.startswith("registry login ")]), 1
                )
                pushes = [line for line in log if line.startswith("push ")]
                self.assertIn(f"_dist/provider-helm-{version}.tgz", pushes[0])
                self.assertIn(f"oci://registry.invalid/drycc-addons/{channel}", pushes[0])
                references = (root / "registry-state").read_text(encoding="utf-8").splitlines()
                self.assertEqual(
                    references,
                    [f"oci://registry.invalid/drycc-addons/{channel}/provider-helm:{version}"],
                )

    def test_publication_uses_temporary_cwd_and_preserves_source_artifacts(self):
        before = source_dist_snapshot()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = self.run_publication(root, "")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(source_dist_snapshot(), before)
            self.assertTrue(
                (root / "_dist" / "provider-helm-0.1.0-testing.42.tgz").is_file()
            )

    def test_publication_fails_closed_when_tag_existence_cannot_be_checked(self):
        for error in (
            "registry temporarily unavailable",
            "registry endpoint not found",
        ):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                result = self.run_publication(root, "", {"FAKE_HELM_LOOKUP_ERROR": error})
                self.assertEqual(result.returncode, 1)
                self.assertIn("could not verify", result.stderr)
                self.assertFalse((root / "make.log").exists())
                log = (root / "helm.log").read_text(encoding="utf-8")
                self.assertNotIn("package ", log)
                self.assertNotIn("push ", log)
                self.assertNotIn("registry login", log)

    def test_stable_tag_must_equal_v_plus_the_base_chart_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = self.run_publication(root, "v0.1.1")
            self.assertEqual(result.returncode, 1)
            self.assertIn("tag must be v0.1.0", result.stderr)
            self.assertFalse((root / "make.log").exists())
            log = (root / "helm.log").read_text(encoding="utf-8")
            self.assertNotIn("push ", log)
            self.assertNotIn("registry login", log)


if __name__ == "__main__":
    unittest.main()
