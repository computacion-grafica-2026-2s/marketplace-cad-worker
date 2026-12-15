"""Catalogue domain: which templates, parameters and values each group can build.

The format is shared with the backend (`scripts/catalog_domain.py`):

    {"<template_id>": {
        "group": "<group>",
        "parameters": {"<name>": ["value", ...]},
        "numeric": {"<name>": {"min": N, "max": N, "step": N, "unit": "cm"}},
        "combinations": N,
    }}

`parameters` are the ENUM values (strings, in domain order); `numeric` holds the continuous NUMBER
parameters (largo/ancho) with their inclusive range and grid step in centimetres, and is `{}` for a
group with none. `combinations` is still the product of the ENUM value counts only (numbers are
continuous and never multiply it). Template ids are sorted. `check-domain` compares two such documents.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from catalog_builder.groups import create_group, resolve_group_names

Domain = dict[str, dict[str, Any]]

NUMERIC_UNIT = "cm"


class DomainError(Exception):
    """A domain file is missing, is not JSON or does not have the expected shape."""


def _number(value: float) -> int | float:
    """Emit a whole number as an int so the JSON stays `1`, not `1.0`."""
    return int(value) if float(value).is_integer() else float(value)


def _numeric_section(group: Any) -> dict[str, dict[str, int | float | str]]:
    """The NUMBER parameters of a group as {name: {min, max, step, unit}}, in declared order."""
    section: dict[str, dict[str, int | float | str]] = {}
    for name, (low, high, step) in group.numeric_parameters.items():
        section[name] = {
            "min": _number(low),
            "max": _number(high),
            "step": _number(step),
            "unit": NUMERIC_UNIT,
        }
    return section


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
            "numeric": _numeric_section(group),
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
        if "numeric" in entry:
            _validate_numeric_section(entry["numeric"], where)
    return domain


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate_numeric_section(numeric: Any, where: str) -> None:
    """A 'numeric' section is an object of {name: {min, max, step, unit}} with numeric bounds."""
    if not isinstance(numeric, dict):
        raise DomainError(f"{where}: 'numeric' must be an object (use {{}} when there are no numbers)")
    for name, spec in numeric.items():
        if not isinstance(spec, dict):
            raise DomainError(f"{where}: numeric {name!r} must be an object")
        for field in ("min", "max", "step"):
            if not _is_number(spec.get(field)):
                raise DomainError(f"{where}: numeric {name!r} '{field}' must be a number")
        if spec.get("unit") != NUMERIC_UNIT:
            raise DomainError(f"{where}: numeric {name!r} 'unit' must be {NUMERIC_UNIT!r}")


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
        problems += _compare_numeric(template, mine.get("numeric", {}), theirs.get("numeric", {}), other_name)
    return problems


def _compare_numeric(
    template: str, mine: Mapping[str, Any], theirs: Mapping[str, Any], other_name: str
) -> list[str]:
    """Compare the numeric sections of one template: presence and per-field (min/max/step/unit)."""
    problems: list[str] = []
    for name in sorted(set(mine) | set(theirs)):
        if name not in theirs:
            problems.append(
                f"template {template!r}: numeric parameter {name!r} in the builder but missing from {other_name}"
            )
        elif name not in mine:
            problems.append(
                f"template {template!r}: numeric parameter {name!r} in {other_name} but missing from the builder"
            )
        else:
            for field in ("min", "max", "step", "unit"):
                if mine[name].get(field) != theirs[name].get(field):
                    problems.append(
                        f"template {template!r}, numeric {name!r}: {field} is {mine[name].get(field)!r} in the "
                        f"builder, {theirs[name].get(field)!r} in {other_name}"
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
