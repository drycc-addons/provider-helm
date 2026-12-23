import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from chart_harness import ROOT


class E2EImageProvisioningTest(unittest.TestCase):
    def test_valkey_image_is_pulled_before_archive_save(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            api_root = root / "api"
            runtime_root = root / "runtime"
            (api_root / "charts" / "api").mkdir(parents=True)
            (runtime_root / "charts" / "runtime").mkdir(parents=True)
            (runtime_root / "_tests" / "fixtures").mkdir(parents=True)
            (runtime_root / "_tests" / "fixtures" / "provider-helm-values.yaml").write_text(
                "{}\n", encoding="utf-8"
            )
            (runtime_root / "_scripts").mkdir()
            (runtime_root / "_scripts" / "dependencies.sh").write_text(
                "exit 0\n", encoding="utf-8"
            )
            bin_root = root / "bin"
            bin_root.mkdir()
            podman_log = root / "podman.log"

            def executable(name, content):
                path = bin_root / name
                path.write_text(content, encoding="utf-8")
                path.chmod(0o755)

            executable("helm", "#!/bin/sh\nexit 0\n")
            executable("make", "#!/bin/sh\nexit 0\n")
            executable("kind", "#!/bin/sh\nexit 0\n")
            executable(
                "podman",
                "#!/bin/sh\n"
                "printf '%s\\n' \"$*\" >>\"$PODMAN_LOG\"\n"
                "if [ \"$1\" = save ]; then exit 42; fi\n"
                "exit 0\n",
            )
            executable("kubectl", KUBECTL_FAKE)
            environment = {
                **{
                    key: value
                    for key, value in os.environ.items()
                    if key not in {"DEV_REGISTRY", "CODENAME"}
                },
                "PATH": f"{bin_root}:{os.environ['PATH']}",
                "ADDON_API_ROOT": str(api_root),
                "ADDON_RUNTIME_ROOT": str(runtime_root),
                "E2E_DIAGNOSTICS": str(root / "diagnostics.log"),
                "KIND_CLUSTER_NAME": "provider-helm-image-test",
                "PODMAN_LOG": str(podman_log),
            }
            result = subprocess.run(
                ["bash", str(ROOT / "_tests" / "provider-helm-e2e.sh")],
                cwd=ROOT,
                env=environment,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 42, result.stdout + result.stderr)
            commands = podman_log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(
                [command.split(maxsplit=1)[0] for command in commands],
                ["pull", "save"],
                commands,
            )
            image = "docker.io/valkey/valkey:8-alpine"
            self.assertEqual(commands[0], f"pull {image}")
            self.assertTrue(commands[1].endswith(f" {image}"), commands[1])


KUBECTL_FAKE = r'''#!/usr/bin/env python3
import json
import socket
import sys

arguments = sys.argv[1:]
if "port-forward" in arguments:
    port = int(arguments[-1].split(":", 1)[0])
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", port))
        listener.listen()
        while True:
            connection, _ = listener.accept()
            connection.close()
if "get" in arguments and "providers" in arguments:
    json.dump({"items": [{"metadata": {"name": "provider-helm"}}]}, sys.stdout)
elif "get" in arguments and "addonclass/generic" in arguments:
    json.dump({
        "spec": {
            "plans": [{"name": "micro", "defaults": {}, "overrides": {}}],
        },
    }, sys.stdout)
'''


if __name__ == "__main__":
    unittest.main()
