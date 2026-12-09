"""Catalogue domain: which templates, parameters and values each group can build.

The format is shared with the backend (`scripts/catalog_domain.py`):

    {"<template_id>": {"group": "<group>", "parameters": {"<name>": ["value", ...]}, "combinations": N}}

Values are strings in domain order; template ids are sorted. `check-domain` compares two such documents.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from catalog_builder.groups import create_group, resolve_group_names

Domain = dict[str, dict[str, Any]]


class DomainError(Exception):
    """A domain file is missing, is not JSON or does not have the expected shape."""


def builder_domain(selector: str = "all") -> Domain:
    """Domain of the selected groups (default: every production group, `demo` excluded)."""
    domain: Domain = {}
    for name in resolve_group_names(selector):
        group = create_group(name)
        combos = group.combinations()
        parameters: dict[str, list[str]] = {}
        for combo in combos:
            for param, value in combo.params.items():
                values = parameters.setdefault(param, [])
                if value not in values:
                    values.append(value)
        if group.template_id in domain:
            raise DomainError(f"template_id {group.template_id!r} is used by more than one group")
        domain[group.template_id] = {
            "group": group.group,
            "parameters": parameters,
            "combinations": len(combos),
        }
    return dict(sorted(domain.items()))


def dumps(domain: Mapping[str, Any]) -> str:
    """Stable text form: sorted templates, parameters and values in domain order, 2-space indent."""
    return json.dumps(domain, indent=2, ensure_ascii=False) + "\n"


def validate_shape(domain: Any, label: str) -> Domain:
    """Check the structure of a loaded document and return it typed."""
    if not isinstance(domain, dict):
        raise DomainError(f"{label}: the top level must be an object keyed by template_id")
    for template, entry in domain.items():
        where = f"{label}: {template!r}"
        if not isinstance(entry, dict):
            raise DomainError(f"{where}: must be an object")
        if not isinstance(entry.get("group"), str):
            raise DomainError(f"{where}: 'group' must be a string")
        if not isinstance(entry.get("combinations"), int) or isinstance(entry.get("combinations"), bool):
            raise DomainError(f"{where}: 'combinations' must be an integer")
        parameters = entry.get("parameters")
        if not isinstance(parameters, dict):
            raise DomainError(f"{where}: 'parameters' must be an object")
        for name, values in parameters.items():
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                raise DomainError(f"{where}: values of {name!r} must be a list of strings")
    return domain


def load_domain(path: Path) -> Domain:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DomainError(f"{path}: not valid JSON ({exc})") from exc
    return validate_shape(raw, str(path))


def compare_domains(builder: Mapping[str, Any], other: Mapping[str, Any], other_name: str) -> list[str]:
    """Differences in both directions, as readable lines. An empty list means the domains match.

    Value order is not a difference here (only sets of values are compared); `order_warnings` reports it.
    """
    problems: list[str] = []
    for template in sorted(set(builder) | set(other)):
        if template not in other:
            problems.append(f"template {template!r}: in the builder but missing from {other_name}")
            continue
        if template not in builder:
            problems.append(f"template {template!r}: in {other_name} but missing from the builder")
            continue
        mine, theirs = builder[template], other[template]
        if mine["group"] != theirs["group"]:
            problems.append(
                f"template {template!r}: group is {mine['group']!r} in the builder, {theirs['group']!r} in {other_name}"
            )
        if mine["combinations"] != theirs["combinations"]:
            problems.append(
                f"template {template!r}: {mine['combinations']} combinations in the builder, "
                f"{theirs['combinations']} in {other_name}"
            )
        mine_params, their_params = mine["parameters"], theirs["parameters"]
        for param in sorted(set(mine_params) | set(their_params)):
            if param not in their_params:
                problems.append(
                    f"template {template!r}: parameter {param!r} in the builder but missing from {other_name}"
                )
            elif param not in mine_params:
                problems.append(
                    f"template {template!r}: parameter {param!r} in {other_name} but missing from the builder"
                )
            else:
                only_mine = [v for v in mine_params[param] if v not in their_params[param]]
                only_theirs = [v for v in their_params[param] if v not in mine_params[param]]
                if only_mine:
                    problems.append(
                        f"template {template!r}, parameter {param!r}: values in the builder but missing from "
                        f"{other_name}: {only_mine}"
                    )
                if only_theirs:
                    problems.append(
                        f"template {template!r}, parameter {param!r}: values in {other_name} but missing from "
                        f"the builder: {only_theirs}"
                    )
    return problems


def order_warnings(builder: Mapping[str, Any], other: Mapping[str, Any], other_name: str) -> list[str]:
    """Parameters whose values are the same set but listed in a different order."""
    warnings: list[str] = []
    for template in sorted(set(builder) & set(other)):
        for param in sorted(set(builder[template]["parameters"]) & set(other[template]["parameters"])):
            mine = builder[template]["parameters"][param]
            theirs = other[template]["parameters"][param]
            if mine != theirs and sorted(mine) == sorted(theirs):
                warnings.append(
                    f"template {template!r}, parameter {param!r}: same values, different order "
                    f"(builder {mine}, {other_name} {theirs})"
                )
    return warnings
