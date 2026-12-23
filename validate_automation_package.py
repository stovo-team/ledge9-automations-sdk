#!/usr/bin/env python3
"""Validate one or more Ledge9 automation packages and their eval cases."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml


ALLOWED_STEPS = {
    "knowledge.search",
    "knowledge.answer",
    "connector.read",
    "llm.draft",
    "action.propose",
}
APPROVAL_MODES = {"dry_run", "human_approval", "auto"}
RISK_LEVELS = {"low", "medium", "high"}
TRIGGER_KINDS = {"connector.event", "schedule.cron", "webhook", "manual"}
ID_PATTERN = re.compile(r"^[a-z0-9]+(?:[.-][a-z0-9]+)*$")
TEMPLATE_PATTERN = re.compile(r"\{\{\s*(trigger(?:\.[A-Za-z0-9_]+)+)\s*\}\}")
OPF_PATTERN = re.compile(r"\A---\s*\n(.*?)\n---(?:\s*\n|\Z)", re.DOTALL)


class ValidationError(ValueError):
    """A package validation failure with a user-facing message."""


class UniqueKeyLoader(yaml.SafeLoader):
    """Safe YAML loader that rejects duplicate mapping keys."""


def _construct_unique_mapping(
    loader: UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise ValidationError(f"duplicate YAML key: {key!r}")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping
)


def load_yaml(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as stream:
            return yaml.load(stream, Loader=UniqueKeyLoader)
    except (OSError, UnicodeError, yaml.YAMLError, ValidationError) as exc:
        raise ValidationError(f"{path}: cannot parse YAML: {exc}") from exc


def require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValidationError(f"{label} must be a YAML mapping")
    return value


def require_string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{label} must be a non-empty string")
    return value


def package_file(package: Path, relative: Any, label: str) -> Path:
    relative_path = Path(require_string(relative, label))
    if relative_path.is_absolute():
        raise ValidationError(f"{label} must be relative to the package")
    root = package.resolve()
    candidate = (root / relative_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValidationError(f"{label} escapes the package directory") from exc
    if not candidate.is_file():
        raise ValidationError(f"{label} file does not exist: {relative_path}")
    return candidate


def validate_trigger(trigger: Any, index: int) -> None:
    label = f"triggers[{index}]"
    item = require_mapping(trigger, label)
    kind = require_string(item.get("kind"), f"{label}.kind")
    if kind not in TRIGGER_KINDS:
        raise ValidationError(f"{label}.kind is unsupported: {kind}")
    if kind == "connector.event":
        require_string(item.get("source"), f"{label}.source")
        require_string(item.get("event_type"), f"{label}.event_type")
    elif kind == "schedule.cron":
        cron = require_string(item.get("cron"), f"{label}.cron")
        if len(cron.split()) != 5:
            raise ValidationError(f"{label}.cron must contain five fields")


def resolve_trigger_value(value: str, event: dict[str, Any], label: str) -> str:
    def replace(match: re.Match[str]) -> str:
        current: Any = event
        for key in match.group(1).split(".")[1:]:
            if not isinstance(current, dict) or key not in current:
                raise ValidationError(f"{label} references missing fixture field {match.group(1)}")
            current = current[key]
        if isinstance(current, (dict, list)) or current is None:
            raise ValidationError(f"{label} fixture value must be a scalar: {match.group(1)}")
        return str(current)

    resolved = TEMPLATE_PATTERN.sub(replace, value)
    if "{{" in resolved or "}}" in resolved:
        raise ValidationError(f"{label} contains a template the eval validator cannot resolve")
    return resolved


def trigger_matches(trigger: dict[str, Any], event: dict[str, Any]) -> bool:
    kind = trigger["kind"]
    if kind == "connector.event":
        return trigger["source"] == event.get("source") and trigger["event_type"] == event.get("event_type")
    if kind == "schedule.cron":
        return event.get("source") == "schedule.cron"
    if kind == "webhook":
        return event.get("source") == "webhook"
    if kind == "manual":
        return event.get("source") == "manual"
    return False


def validate_package(package_arg: Path) -> tuple[str, int, int]:
    package = package_arg.resolve()
    if not package.is_dir():
        raise ValidationError(f"package directory does not exist: {package_arg}")

    manifest = require_mapping(load_yaml(package / "automation.yaml"), "automation.yaml")
    workflow = require_mapping(load_yaml(package / "workflow.yaml"), "workflow.yaml")
    evals = require_mapping(load_yaml(package / "evals" / "cases.yaml"), "evals/cases.yaml")

    for label, document in (("automation.yaml", manifest), ("workflow.yaml", workflow), ("evals/cases.yaml", evals)):
        if document.get("schema_version") != "v1":
            raise ValidationError(f"{label}.schema_version must be 'v1'")

    automation_id = require_string(manifest.get("id"), "automation.yaml.id")
    if not ID_PATTERN.fullmatch(automation_id):
        raise ValidationError("automation.yaml.id may contain lowercase letters, digits, dots, and hyphens")
    require_string(manifest.get("version"), "automation.yaml.version")
    require_string(manifest.get("name"), "automation.yaml.name")
    require_string(manifest.get("description"), "automation.yaml.description")

    triggers = manifest.get("triggers")
    if not isinstance(triggers, list) or not triggers:
        raise ValidationError("automation.yaml.triggers must be a non-empty list")
    for index, trigger in enumerate(triggers):
        validate_trigger(trigger, index)

    required_capabilities = manifest.get("required_capabilities", [])
    if not isinstance(required_capabilities, list) or any(not isinstance(cap, str) or not cap for cap in required_capabilities):
        raise ValidationError("automation.yaml.required_capabilities must be a list of non-empty strings")

    policy = require_mapping(manifest.get("outbound_policy"), "automation.yaml.outbound_policy")
    mode = require_string(policy.get("default_approval_mode"), "outbound_policy.default_approval_mode")
    if mode not in APPROVAL_MODES:
        raise ValidationError(f"unsupported outbound approval mode: {mode}")

    steps = workflow.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ValidationError("workflow.yaml.steps must be a non-empty list")
    step_ids: set[str] = set()
    action_steps: list[dict[str, Any]] = []
    for index, raw_step in enumerate(steps):
        step = require_mapping(raw_step, f"workflow.steps[{index}]")
        step_id = require_string(step.get("id"), f"workflow.steps[{index}].id")
        if step_id in step_ids:
            raise ValidationError(f"workflow step id is duplicated: {step_id}")
        step_ids.add(step_id)
        kind = require_string(step.get("kind"), f"workflow.steps[{index}].kind")
        if kind not in ALLOWED_STEPS:
            raise ValidationError(f"workflow step {step_id} uses unsupported kind: {kind}")
        inputs = step.get("inputs", {})
        if not isinstance(inputs, dict):
            raise ValidationError(f"workflow step {step_id}.inputs must be a mapping")
        if kind == "llm.draft":
            prompt_path = package_file(package, step.get("prompt"), f"workflow step {step_id}.prompt")
            prompt = prompt_path.read_text(encoding="utf-8")
            frontmatter = OPF_PATTERN.match(prompt)
            if not frontmatter:
                raise ValidationError(f"prompt for {step_id} must have Open Prompt Format frontmatter")
            prompt_fields = load_yaml_text(frontmatter.group(1), f"prompt for {step_id}")
            if not isinstance(prompt_fields, dict) or prompt_fields.get("format") not in {"opf/0.2", "opf/0.3"}:
                raise ValidationError(f"prompt for {step_id} must declare format opf/0.2 or opf/0.3")
        if kind == "action.propose":
            capability = require_string(step.get("capability"), f"workflow step {step_id}.capability")
            risk = require_string(step.get("risk_level"), f"workflow step {step_id}.risk_level")
            if risk not in RISK_LEVELS:
                raise ValidationError(f"workflow step {step_id} has unsupported risk_level: {risk}")
            if capability not in required_capabilities:
                raise ValidationError(f"workflow step {step_id} capability is absent from required_capabilities")
            require_string(inputs.get("target"), f"workflow step {step_id}.inputs.target")
            require_string(inputs.get("idempotency_key"), f"workflow step {step_id}.inputs.idempotency_key")
            action_steps.append(step)

    cases = evals.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValidationError("evals/cases.yaml.cases must be a non-empty list")
    case_ids: set[str] = set()
    fixture_paths: set[Path] = set()
    for index, raw_case in enumerate(cases):
        case = require_mapping(raw_case, f"evals.cases[{index}]")
        case_id = require_string(case.get("id"), f"evals.cases[{index}].id")
        if case_id in case_ids:
            raise ValidationError(f"eval case id is duplicated: {case_id}")
        case_ids.add(case_id)
        fixture_path = package_file(package, case.get("fixture"), f"eval case {case_id}.fixture")
        fixture_paths.add(fixture_path)
        try:
            event = json.loads(fixture_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValidationError(f"eval fixture {fixture_path}: cannot parse JSON: {exc}") from exc
        event = require_mapping(event, f"fixture for eval case {case_id}")
        for field in ("event_id", "tenant_id", "source", "event_type", "payload"):
            if field not in event:
                raise ValidationError(f"fixture for eval case {case_id} is missing {field}")
        if not isinstance(event["payload"], dict):
            raise ValidationError(f"fixture for eval case {case_id}.payload must be a mapping")
        if not any(trigger_matches(trigger, event) for trigger in triggers):
            raise ValidationError(f"eval case {case_id} fixture does not match any manifest trigger")

        expect = require_mapping(case.get("expect"), f"eval case {case_id}.expect")
        proposals = expect.get("proposed_actions")
        if not isinstance(proposals, list):
            raise ValidationError(f"eval case {case_id}.expect.proposed_actions must be a list")
        if len(proposals) != len(action_steps):
            raise ValidationError(
                f"eval case {case_id} expects {len(proposals)} proposals, workflow has {len(action_steps)}"
            )
        for action_index, (raw_expected, step) in enumerate(zip(proposals, action_steps)):
            expected = require_mapping(raw_expected, f"eval case {case_id}.proposed_actions[{action_index}]")
            for field in ("capability", "risk_level", "target", "idempotency_key"):
                require_string(expected.get(field), f"eval case {case_id}.proposed_actions[{action_index}].{field}")
            if expected["capability"] != step["capability"]:
                raise ValidationError(f"eval case {case_id} proposal {action_index} capability does not match workflow")
            if expected["risk_level"] != step["risk_level"]:
                raise ValidationError(f"eval case {case_id} proposal {action_index} risk_level does not match workflow")
            for field in ("target", "idempotency_key"):
                resolved = resolve_trigger_value(step["inputs"][field], event, f"eval case {case_id} {field}")
                if expected[field] != resolved:
                    raise ValidationError(
                        f"eval case {case_id} proposal {action_index} {field} mismatch: "
                        f"expected {expected[field]!r}, workflow resolves to {resolved!r}"
                    )

    fixtures_dir = package / "fixtures"
    if fixtures_dir.is_dir():
        untested = [path for path in fixtures_dir.rglob("*.json") if path.resolve() not in fixture_paths]
        if untested:
            relative = ", ".join(str(path.relative_to(package)) for path in untested)
            raise ValidationError(f"fixture files have no eval case: {relative}")

    return automation_id, len(steps), len(cases)


def load_yaml_text(text: str, label: str) -> Any:
    try:
        return yaml.load(text, Loader=UniqueKeyLoader)
    except (yaml.YAMLError, ValidationError) as exc:
        raise ValidationError(f"{label}: cannot parse frontmatter: {exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Ledge9 automation packages and eval cases.")
    parser.add_argument("packages", nargs="+", type=Path, help="package directories to validate")
    args = parser.parse_args()

    failures = 0
    for package in args.packages:
        try:
            automation_id, step_count, case_count = validate_package(package)
        except ValidationError as exc:
            failures += 1
            print(f"FAIL {package}: {exc}", file=sys.stderr)
        else:
            print(f"PASS {package}: {automation_id} ({step_count} steps, {case_count} eval case(s))")
    if failures:
        print(f"Validation failed: {failures} package(s)", file=sys.stderr)
        return 1
    print(f"Validated {len(args.packages)} package(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
