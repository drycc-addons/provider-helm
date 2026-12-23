import copy
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts" / "provider-helm"
API_ROOT = Path(os.environ.get("ADDON_API_ROOT", ROOT.parent / "api"))
TEST_PYTHON = sys.executable


def run_helm(arguments, values=None, chart=CHART):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        command = ["helm", *arguments]
        command = [str(chart) if argument == "{chart}" else argument for argument in command]
        if values is not None:
            values_file = root / "values.yaml"
            values_file.write_text(yaml.safe_dump(values), encoding="utf-8")
            command.extend(["--values", str(values_file)])
        environment = {
            **os.environ,
            "HOME": str(root),
            "HELM_CACHE_HOME": str(root / "helm-cache"),
            "HELM_CONFIG_HOME": str(root / "helm-config"),
            "HELM_DATA_HOME": str(root / "helm-data"),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        return subprocess.run(
            command,
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
        )


def template(values=None, name="sample", namespace="application", chart=CHART):
    return run_helm(
        [
            "template",
            name,
            "{chart}",
            "--namespace",
            namespace,
        ],
        values,
        chart,
    )


def documents(result):
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return [document for document in yaml.safe_load_all(result.stdout) if document]


def render(values=None, name="sample", namespace="application"):
    return documents(template(values, name, namespace))


def development_template(addon, values=None, name="sample", namespace="application"):
    with tempfile.TemporaryDirectory() as directory:
        chart = Path(directory) / "provider-helm"
        shutil.copytree(CHART, chart)
        shutil.rmtree(chart / "files")
        template_root = ROOT / "templates" / addon
        shutil.copytree(template_root / "files", chart / "files")
        class_directories = [path for path in (chart / "files").iterdir() if path.is_dir()]
        if len(class_directories) != 1:
            raise AssertionError(f"expected one development class, got {class_directories}")
        shutil.copytree(
            template_root / "instance",
            chart / "templates" / class_directories[0].name,
        )
        return template(values, name, namespace, chart)


def development_render(addon, values=None, name="sample", namespace="application"):
    return documents(development_template(addon, values, name, namespace))


def validation_errors(schema, instance):
    validator = Draft202012Validator({"type": "object", "properties": schema})
    return sorted(
        validator.iter_errors(instance),
        key=lambda error: [str(part) for part in error.absolute_path],
    )


def by_kind(resources, kind):
    return [resource for resource in resources if resource.get("kind") == kind]


def one(resources, kind, name=None):
    matches = [
        resource
        for resource in by_kind(resources, kind)
        if name is None or resource["metadata"]["name"] == name
    ]
    if len(matches) != 1:
        raise AssertionError(
            f"expected one {kind} named {name!r}, got "
            f"{[item['metadata']['name'] for item in matches]}"
        )
    return matches[0]


def load_class(addon):
    root = CHART / "files" / addon
    return {
        "meta": yaml.safe_load((root / "meta.yaml").read_text(encoding="utf-8")),
        "plans": yaml.safe_load((root / "plans.yaml").read_text(encoding="utf-8")),
        "schema": yaml.safe_load((root / "schema.yaml").read_text(encoding="utf-8")),
    }


def merge_instance(plan, parameters):
    def merge(target, source):
        for key, value in source.items():
            if isinstance(value, dict) and isinstance(target.get(key), dict):
                merge(target[key], value)
            else:
                target[key] = copy.deepcopy(value)

    instance = {}
    for values in (plan["defaults"], parameters, plan["overrides"]):
        merge(instance, values)
    return instance


def conformance(command, *arguments, stdin=None):
    environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [TEST_PYTHON, "-m", "conformance", command, *map(str, arguments)],
        cwd=API_ROOT,
        env=environment,
        input=stdin,
        capture_output=True,
        text=True,
    )
