"""`list --json`, `check-domain` and the committed domain snapshot."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from catalog_builder.cli import main
from catalog_builder.domain import DomainError, builder_domain, compare_domains, load_domain

SNAPSHOT = Path(__file__).parent / "fixtures" / "catalog_domains.json"


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def write(tmp_path: Path, data: Any) -> Path:
    path = tmp_path / "other.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_list_json_has_the_agreed_shape_and_counts(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "list", "--json")
    assert code == 0
    data = json.loads(out)
    assert list(data) == sorted(data) == ["exterior-study", "interior-study", "music-box"]
    assert {k: v["combinations"] for k, v in data.items()} == {
        "music-box": 15,
        "exterior-study": 36,
        "interior-study": 6,
    }
    assert data["interior-study"] == {
        "group": "muebles_interior",
        "parameters": {
            "cajon": ["sin", "con"],
            "acabado": ["roble", "nogal", "blanco"],
        },
        "numeric": {
            "largo": {"min": 80, "max": 200, "step": 1, "unit": "cm"},
            "ancho": {"min": 40, "max": 100, "step": 1, "unit": "cm"},
        },
        "combinations": 6,
    }
    # The exterior carries the same numeric parameters with its own range; the music box has none.
    assert data["exterior-study"]["numeric"] == {
        "largo": {"min": 120, "max": 300, "step": 1, "unit": "cm"},
        "ancho": {"min": 90, "max": 200, "step": 1, "unit": "cm"},
    }
    assert data["music-box"]["numeric"] == {}
    assert "demo" not in out
    for entry in data.values():
        assert set(entry) == {"group", "parameters", "numeric", "combinations"}
        assert all(isinstance(v, str) for values in entry["parameters"].values() for v in values)
        for spec in entry["numeric"].values():
            assert set(spec) == {"min", "max", "step", "unit"}
            assert spec["unit"] == "cm"


def test_the_product_of_the_domain_matches_the_combination_count() -> None:
    for entry in builder_domain().values():
        product = 1
        for values in entry["parameters"].values():
            product *= len(values)
        assert product == entry["combinations"]


def test_list_json_is_the_committed_snapshot(capsys: pytest.CaptureFixture[str]) -> None:
    """A domain change must be a visible decision: regenerate the snapshot (see the README) in the same PR."""
    code, out, _ = run(capsys, "list", "--json")
    assert code == 0
    assert json.loads(out) == json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert out == SNAPSHOT.read_text(encoding="utf-8")  # byte-for-byte, so the diff stays readable


def test_check_domain_passes_when_the_files_match(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(capsys, "check-domain", "--domains", str(SNAPSHOT))
    assert code == 0, err
    assert "3 templates, 57 combinations" in out
    # Key order in the other file does not matter.
    shuffled = {
        k: json.loads(SNAPSHOT.read_text())[k] for k in ("music-box", "interior-study", "exterior-study")
    }
    code, _, err = run(capsys, "check-domain", "--domains", str(write(tmp_path, shuffled)))
    assert code == 0, err


def test_value_order_difference_is_a_warning_not_a_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = json.loads(SNAPSHOT.read_text())
    data["interior-study"]["parameters"]["acabado"].reverse()
    code, out, _ = run(capsys, "check-domain", "--domains", str(write(tmp_path, data)))
    assert code == 0
    assert "different order" in out


def test_check_domain_reports_what_the_other_file_lacks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = json.loads(SNAPSHOT.read_text())
    del data["music-box"]
    data["exterior-study"]["parameters"]["acabado"].remove("acero")
    del data["interior-study"]["parameters"]["cajon"]
    data["exterior-study"]["combinations"] = 18
    code, out, err = run(capsys, "check-domain", "--domains", str(write(tmp_path, data)))
    assert code == 1
    assert out == ""
    assert "template 'music-box': in the builder but missing from" in err
    assert "parameter 'cajon' in the builder but missing from" in err
    assert "values in the builder but missing from" in err
    assert "['acero']" in err
    assert "36 combinations in the builder, 18 in" in err


def test_check_domain_reports_what_the_builder_lacks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = json.loads(SNAPSHOT.read_text())
    data["drone-chassis"] = {"group": "chasis_drones", "parameters": {"brazos": ["4"]}, "combinations": 1}
    data["music-box"]["parameters"]["color"] = ["rojo"]
    data["music-box"]["parameters"]["tamano"].append("gigante")
    code, _, err = run(capsys, "check-domain", "--domains", str(write(tmp_path, data)))
    assert code == 1
    assert "template 'drone-chassis': in" in err
    assert "but missing from the builder" in err
    assert "parameter 'color' in" in err
    assert "values in" in err
    assert "['gigante']" in err


def test_check_domain_reports_a_group_mismatch() -> None:
    mine = builder_domain()
    other = copy.deepcopy(mine)
    other["music-box"]["group"] = "otro"
    assert any("group is 'cajas_musicales'" in p for p in compare_domains(mine, other, "x"))
    assert compare_domains(mine, copy.deepcopy(mine), "x") == []


def test_check_domain_ignores_demo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert "demo" not in builder_domain()
    code, _, err = run(capsys, "check-domain", "--domains", str(SNAPSHOT))
    assert code == 0, err


@pytest.mark.parametrize(
    "content",
    ["not json", "[]", '{"x": 1}', '{"x": {"group": "g", "parameters": {"p": [1]}, "combinations": 1}}'],
)
def test_check_domain_rejects_malformed_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str
) -> None:
    path = tmp_path / "bad.json"
    path.write_text(content, encoding="utf-8")
    code, _, err = run(capsys, "check-domain", "--domains", str(path))
    assert code == 2
    assert err.startswith("error:")
    with pytest.raises(DomainError):
        load_domain(path)


def test_check_domain_missing_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run(capsys, "check-domain", "--domains", str(tmp_path / "nope.json"))
    assert code == 1
    assert "error:" in err
