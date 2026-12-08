from pathlib import Path

import pytest
import yaml

from necsora_conventions import (
    best_version,
    check_application,
    check_component,
    is_valid_range,
    normalize_tag,
    satisfies,
)
from necsora_conventions.cli import main

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def manifest(name: str) -> dict:
    return yaml.safe_load((EXAMPLES / "components" / name / "component.yaml").read_text())


def test_examples_pass_the_cli():
    files = [str(p) for p in EXAMPLES.glob("components/*/component.yaml")]
    files += [str(p) for p in EXAMPLES.glob("events/*.json")]
    files += [str(p) for p in EXAMPLES.glob("applications/*.yaml")]
    assert main([*files, "--components", str(EXAMPLES / "components")]) == 0


def test_file_lookup_is_pluggable():
    doc = manifest("notifications")
    present = {"./api/openapi.yaml", "./events/notification.sent.json"}
    errors = check_component(doc, check_files=True, file_exists=lambda ref: ref in present)
    assert errors == ["referenced file not found: ./events/notification.failed.json"]


def test_naming_rules():
    doc = manifest("notifications")
    doc["provides"]["events"][0]["type"] = "com.necsora.other.notification.sent"
    assert any("must start with 'com.necsora.notifications.'" in e for e in check_component(doc))


def test_local_sources_need_a_base():
    app = yaml.safe_load((EXAMPLES / "applications" / "association-manager.yaml").read_text())
    catalog = {n: manifest(n) for n in ("identity", "notifications", "agent-runner")}
    errors = check_application(app, None, catalog)
    assert any("local source" in e for e in errors)


@pytest.mark.parametrize(
    ("version", "spec", "ok"),
    [
        ("0.1.3", "^0.1", True),
        ("0.2.0", "^0.1", False),
        ("1.4.0", "^1.2", True),
        ("1.5.0", ">=1.0.0 <2.0.0", True),
        ("2.0.0", ">=1.0.0 <2.0.0", False),
    ],
)
def test_satisfies(version, spec, ok):
    assert satisfies(version, spec) is ok


def test_version_helpers():
    assert normalize_tag("v1.2.3") == "1.2.3"
    assert normalize_tag("release-1") is None
    versions = ["0.1.0", "0.1.5", "0.2.0-rc.1", "0.2.0", "1.0.0"]
    assert best_version(versions, "^0.1") == "0.1.5"
    assert best_version(versions, "latest") == "1.0.0"
    assert best_version(["0.2.0-rc.1", "0.2.0"], None) == "0.2.0"
    assert best_version(versions, "^3") is None


def test_invalid_ranges_are_reported_not_raised():
    assert is_valid_range(">=1.0.0 <2.0.0") and is_valid_range("^0.1") and is_valid_range("1")
    assert not is_valid_range("abc") and not is_valid_range("") and not is_valid_range("^^1")
    with pytest.raises(ValueError):
        satisfies("1.0.0", "garbage")
    assert best_version(["1.0.0"], "garbage") is None
    app = {
        "apiVersion": "necsora.com/v0",
        "kind": "Application",
        "metadata": {"name": "x", "version": "0.1.0", "description": "x"},
        "components": [{"name": "notifications", "version": "not-a-range"}],
    }
    errors = check_application(app, None, {"notifications": manifest("notifications")})
    assert errors == ["component 'notifications': invalid version range 'not-a-range'"]
