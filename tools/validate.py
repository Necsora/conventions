#!/usr/bin/env python3
"""Necsora manifest validator (spec v0).

Usage:
    python tools/validate.py <file> [<file> ...] [--components DIR] [--check-files]

Automatically detects:
  - component manifests   (kind: Component)
  - application manifests (kind: Application)
  - CloudEvents events     (JSON files with "specversion")

For applications, --components points to a directory containing
<name>/component.yaml for each component in the catalog.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS = ROOT / "schemas"


# --------------------------------------------------------------------------- schemas

def load_registry() -> tuple[Registry, dict[str, dict]]:
    schemas = {}
    resources = []
    for path in SCHEMAS.glob("*.schema.json"):
        schema = json.loads(path.read_text(encoding="utf-8"))
        schemas[path.name] = schema
        resources.append((schema["$id"], Resource.from_contents(schema)))
    return Registry().with_resources(resources), schemas


REGISTRY, SCHEMA_FILES = load_registry()


def schema_errors(doc: dict, schema_file: str) -> list[str]:
    validator = Draft202012Validator(
        SCHEMA_FILES[schema_file], registry=REGISTRY, format_checker=FormatChecker()
    )
    out = []
    for err in sorted(validator.iter_errors(doc), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(p) for p in err.absolute_path) or "(root)"
        out.append(f"schema: {where}: {err.message}")
    return out


# --------------------------------------------------------------------------- versions

def parse_version(text: str) -> tuple[int, int, int]:
    core = re.split(r"[-+]", text.strip(), maxsplit=1)[0]
    parts = [int(p) for p in core.split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])  # type: ignore[return-value]


def _caret_upper(text: str) -> tuple[int, int, int]:
    given = text.split(".")
    major, minor, patch = parse_version(text)
    if major > 0 or len(given) == 1:
        return (major + 1, 0, 0)
    if minor > 0 or len(given) == 2:
        return (0, minor + 1, 0)
    return (0, 0, patch + 1)


def satisfies(version: str, spec: str) -> bool:
    """Supports: 1.2.3, ^1.2, ~1.2.3, >=1.0.0, <2.0.0 and space-separated combinations."""
    v = parse_version(version)
    for clause in spec.split():
        if clause.startswith("^"):
            base = clause[1:]
            if not (parse_version(base) <= v < _caret_upper(base)):
                return False
        elif clause.startswith("~"):
            base = clause[1:]
            major, minor, _ = parse_version(base)
            upper = (major, minor + 1, 0) if len(base.split(".")) > 1 else (major + 1, 0, 0)
            if not (parse_version(base) <= v < upper):
                return False
        else:
            m = re.match(r"^(>=|<=|>|<|=)?(.+)$", clause)
            op, target = (m.group(1) or "="), parse_version(m.group(2))
            ok = {
                ">=": v >= target, "<=": v <= target, ">": v > target,
                "<": v < target, "=": v == target,
            }[op]
            if not ok:
                return False
    return True


# --------------------------------------------------------------------------- rules

def env_prefix(name: str) -> str:
    return name.upper().replace("-", "_") + "_"


def check_component(doc: dict, base: Path, check_files: bool) -> list[str]:
    errors = schema_errors(doc, "component.schema.json")
    if errors:
        return errors

    name = doc["metadata"]["name"]
    provides = doc.get("provides", {})

    for ev in provides.get("events", []):
        if not ev["type"].startswith(f"com.necsora.{name}."):
            errors.append(f"event '{ev['type']}': must start with 'com.necsora.{name}.'")

    prefix = env_prefix(name)
    for var in doc.get("config", []):
        if not var["name"].startswith(prefix):
            errors.append(f"config '{var['name']}': must start with '{prefix}'")

    for scope in doc.get("security", {}).get("scopes", []):
        if not scope.startswith(f"{name}:"):
            errors.append(f"scope '{scope}': must start with '{name}:'")

    if provides.get("mcp", {}).get("enabled") and "api" not in provides:
        errors.append("provides.mcp.enabled requires provides.api")

    resource_names = [r["name"] for r in doc.get("requires", {}).get("resources", [])]
    if len(resource_names) != len(set(resource_names)):
        errors.append("requires.resources: duplicate names")

    if check_files:
        refs = []
        if "api" in provides:
            refs.append(provides["api"]["openapi"])
        refs += [ev["schema"] for ev in provides.get("events", []) if "schema" in ev]
        for ref in refs:
            if not (base / ref).exists():
                errors.append(f"referenced file not found: {ref}")

    return errors


def load_catalog(directory: Path | None) -> dict[str, dict]:
    catalog = {}
    if directory:
        for path in sorted(directory.glob("*/component.yaml")):
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
            catalog[doc["metadata"]["name"]] = doc
    return catalog


def check_application(doc: dict, base: Path, catalog: dict[str, dict]) -> list[str]:
    errors = schema_errors(doc, "application.schema.json")
    if errors:
        return errors

    resources = {r["name"]: r["type"] for r in doc.get("resources", [])}
    entries = doc["components"]
    resolved: dict[str, dict] = {}

    # 1. component resolution
    for entry in entries:
        name = entry["name"]
        if name in resolved:
            errors.append(f"component '{name}' declared twice")
            continue
        if "source" in entry:
            path = (base / entry["source"] / "component.yaml").resolve()
            if not path.exists():
                errors.append(f"component '{name}': manifest not found at {path}")
                continue
            manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
        elif name in catalog:
            manifest = catalog[name]
        else:
            errors.append(f"component '{name}': not found in the catalog (use --components)")
            continue

        if manifest["metadata"]["name"] != name:
            errors.append(f"component '{name}': the manifest is named '{manifest['metadata']['name']}'")
        version = manifest["metadata"]["version"]
        if "version" in entry and not satisfies(version, entry["version"]):
            errors.append(f"component '{name}': version {version} does not satisfy '{entry['version']}'")
        resolved[name] = manifest

    published = {
        ev["type"]
        for m in resolved.values()
        for ev in m.get("provides", {}).get("events", [])
    }

    # 2. dependencies, resources, configuration, events
    for entry in entries:
        name = entry["name"]
        manifest = resolved.get(name)
        if not manifest:
            continue
        requires = manifest.get("requires", {})

        for dep in requires.get("components", []):
            other = resolved.get(dep["name"])
            if not other:
                errors.append(f"'{name}' requires component '{dep['name']}', which is missing from the application")
            elif not satisfies(other["metadata"]["version"], dep["version"]):
                errors.append(
                    f"'{name}' requires '{dep['name']}' {dep['version']}, "
                    f"found {other['metadata']['version']}"
                )

        bindings = entry.get("bindings", {})
        for res in requires.get("resources", []):
            target = bindings.get(res["name"])
            if target is None:
                same_type = [n for n, t in resources.items() if t == res["type"]]
                if res["name"] in resources and resources[res["name"]] == res["type"]:
                    target = res["name"]
                elif len(same_type) == 1:
                    target = same_type[0]
                else:
                    errors.append(
                        f"'{name}': resource '{res['name']}' ({res['type']}) is not bound "
                        f"(add a binding or a resource of type {res['type']})"
                    )
                    continue
            if target not in resources:
                errors.append(f"'{name}': binding to non-existent resource '{target}'")
            elif resources[target] != res["type"]:
                errors.append(
                    f"'{name}': resource '{res['name']}' requires {res['type']}, "
                    f"'{target}' is {resources[target]}"
                )

        provided = set(entry.get("config", {})) | set(entry.get("secretRef", []))
        for var in manifest.get("config", []):
            if var.get("required") and "default" not in var and var["name"] not in provided:
                errors.append(f"'{name}': required variable {var['name']} is not set")
        known = {v["name"] for v in manifest.get("config", [])}
        for var in provided - known:
            errors.append(f"'{name}': variable {var} is not declared in the component manifest")

        for ev in manifest.get("consumes", {}).get("events", []):
            if ev.get("required") and ev["type"] not in published:
                errors.append(f"'{name}': consumes '{ev['type']}' but no component publishes it")

    # 3. gateway
    paths = set()
    for route in doc.get("gateway", {}).get("routes", []):
        if route["component"] not in resolved:
            errors.append(f"gateway: route {route['path']} points to missing component '{route['component']}'")
        elif "api" not in resolved[route["component"]].get("provides", {}):
            errors.append(f"gateway: '{route['component']}' does not expose an API")
        if route["path"] in paths:
            errors.append(f"gateway: duplicate path {route['path']}")
        paths.add(route["path"])

    return errors


def check_event(doc: dict) -> list[str]:
    errors = schema_errors(doc, "event-envelope.schema.json")
    if not errors:
        component = doc["source"].lstrip("/")
        if not doc["type"].startswith(f"com.necsora.{component}."):
            errors.append(f"type '{doc['type']}' is inconsistent with source '{doc['source']}'")
    return errors


# --------------------------------------------------------------------------- main

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--components", type=Path, help="catalog directory: <name>/component.yaml")
    parser.add_argument("--check-files", action="store_true", help="check files referenced by component manifests")
    args = parser.parse_args()

    catalog = load_catalog(args.components)
    failed = False

    for path in args.files:
        text = path.read_text(encoding="utf-8")
        doc = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)

        if isinstance(doc, dict) and "specversion" in doc:
            kind, errors = "Event", check_event(doc)
        elif isinstance(doc, dict) and doc.get("kind") == "Component":
            kind, errors = "Component", check_component(doc, path.parent, args.check_files)
        elif isinstance(doc, dict) and doc.get("kind") == "Application":
            kind, errors = "Application", check_application(doc, path.parent, catalog)
        else:
            kind, errors = "?", ["unrecognized document type"]

        if errors:
            failed = True
            print(f"✗ {path} [{kind}]")
            for err in errors:
                print(f"    - {err}")
        else:
            print(f"✓ {path} [{kind}]")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
