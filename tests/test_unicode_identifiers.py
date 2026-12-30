"""Unicode tool and property names survive schema comparison and reporting."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from toolschema_doctor import audit_tools, diff_schemas, diff_tools, load_tools_from_data
from toolschema_doctor.cli import main

TOOL_NAME = "उपयोगकर्ता"
PROPERTIES = ("user_名前", "résumé", "城市")


def tool_data() -> dict:
    return {
        "name": TOOL_NAME,
        "description": "Look up a user by their details.",
        "inputSchema": {
            "type": "object",
            "properties": {
                name: {"type": "string", "description": f"Value for {name}"}
                for name in PROPERTIES
            },
            "required": [PROPERTIES[0]],
        },
    }


def load_tool(data: dict):
    tools, diagnostics = load_tools_from_data(data, source="unicode.json")
    assert not diagnostics
    assert len(tools) == 1
    return tools


@pytest.mark.parametrize("direction", ["input", "output"])
def test_identical_unicode_contracts_are_compatible(direction: str) -> None:
    data = tool_data()
    same = deepcopy(data)
    assert diff_schemas(data["inputSchema"], same["inputSchema"], direction=direction) == []
    report = diff_tools(load_tool(data), load_tool(same), direction=direction)
    assert report.changes == []
    assert report.exit_code() == 0


@pytest.mark.parametrize("direction", ["input", "output"])
def test_removed_unicode_property_is_reported(direction: str) -> None:
    baseline = tool_data()
    candidate = deepcopy(baseline)
    removed = PROPERTIES[1]
    del candidate["inputSchema"]["properties"][removed]
    report = diff_tools(load_tool(baseline), load_tool(candidate), direction=direction)
    changes = [change for change in report.changes if change.code == "TSD102"]
    assert len(changes) == 1
    assert changes[0].tool_name == TOOL_NAME
    assert changes[0].json_path == f"$.properties.{removed}"
    assert removed in changes[0].message
    assert report.exit_code() == 1

    # An unchanged copy is the negative control for the same property.
    assert not diff_tools(load_tool(baseline), load_tool(baseline), direction=direction).changes


@pytest.mark.parametrize("direction", ["input", "output"])
def test_required_unicode_property_is_reported(direction: str) -> None:
    optional = tool_data()
    required = deepcopy(optional)
    required["inputSchema"]["required"].append(PROPERTIES[2])
    old, new = (optional, required) if direction == "input" else (required, optional)
    changes = diff_schemas(old["inputSchema"], new["inputSchema"], direction=direction)
    required_changes = [change for change in changes if change.code == "TSD103"]
    assert len(required_changes) == 1
    assert required_changes[0].json_path == "$.required"
    assert PROPERTIES[2] in required_changes[0].message
    report = diff_tools(load_tool(old), load_tool(new), direction=direction)
    reported = next(change for change in report.changes if change.code == "TSD103")
    assert reported.tool_name == TOOL_NAME
    assert reported.json_path == "$.required"
    assert PROPERTIES[2] in reported.message
    assert not any(
        change.code == "TSD103"
        for change in diff_schemas(new["inputSchema"], old["inputSchema"], direction=direction)
    )


def test_new_required_unicode_property_reports_its_property_path() -> None:
    baseline = tool_data()
    candidate = deepcopy(baseline)
    name = "配送先"
    candidate["inputSchema"]["properties"][name] = {"type": "string", "description": "Address"}
    candidate["inputSchema"]["required"].append(name)
    report = diff_tools(load_tool(baseline), load_tool(candidate), direction="input")
    change = next(change for change in report.changes if change.code == "TSD103")
    assert change.tool_name == TOOL_NAME
    assert change.json_path == f"$.properties.{name}"
    assert name in change.message
    assert report.exit_code() == 1
    reverse = diff_tools(load_tool(baseline), load_tool(candidate), direction="output")
    assert not any(change.code == "TSD103" for change in reverse.changes)


def test_unicode_identifiers_survive_audit_and_cli_reports(tmp_path: Path, capsys) -> None:
    baseline = tool_data()
    candidate = deepcopy(baseline)
    del baseline["inputSchema"]["properties"][PROPERTIES[1]]["description"]
    del candidate["inputSchema"]["properties"][PROPERTIES[1]]
    report = audit_tools(load_tool(baseline), targets=())
    diagnostic = next(
        d for d in report.diagnostics if d.code == "TSD003" and PROPERTIES[1] in d.json_path
    )
    assert diagnostic.tool_name == TOOL_NAME
    assert diagnostic.json_path == f"$.properties.{PROPERTIES[1]}"
    assert PROPERTIES[1] in diagnostic.message

    old_file, new_file = tmp_path / "old.json", tmp_path / "new.json"
    old_file.write_text(json.dumps(baseline, ensure_ascii=False), encoding="utf-8")
    new_file.write_text(json.dumps(candidate, ensure_ascii=False), encoding="utf-8")
    assert main(["check", str(old_file), "--format", "json"]) in (0, 1)
    audit_json = json.loads(capsys.readouterr().out)
    assert any(
        d["tool_name"] == TOOL_NAME and d["json_path"] == diagnostic.json_path
        for d in audit_json["diagnostics"]
    )
    assert main(["check", str(old_file)]) in (0, 1)
    audit_text = capsys.readouterr().out
    assert TOOL_NAME in audit_text
    assert diagnostic.json_path in audit_text

    for direction in ("input", "output"):
        args = ["diff", str(old_file), str(new_file), "--direction", direction]
        assert main([*args, "--format", "json"]) == 1
        diff_json = json.loads(capsys.readouterr().out)
        change = next(c for c in diff_json["changes"] if c["code"] == "TSD102")
        assert change["tool_name"] == TOOL_NAME
        assert change["json_path"] == diagnostic.json_path
        assert main(args) == 1
        diff_text = capsys.readouterr().out
        assert TOOL_NAME in diff_text
        assert diagnostic.json_path in diff_text
