"""Write bench/plan.json: the measurement plan behind the tables in INFORME.md."""

from __future__ import annotations

import json
from pathlib import Path

CAJAS = "${PLANOS}/cajas_musicales"
DESIGNS = ["Abanico", "Floral", "Llamas", "Mandala", "Rombos"]
SIZES = ["Pequena_110x80x65", "Mediana_150x110x85", "Grande_200x140x105"]

# PRC as recommended: no stored normals (viewer recomputes with the crease angle) and 1 um rounding.
PRC = ["-f", "prc", "--no-normals", "--quantum", "0.001"]
U3D = ["-f", "u3d"]


def main() -> None:
    inputs = {f"{d}_{s.split('_')[0]}": f"{CAJAS}/Caja_v2_{d}_{s}.step" for d in DESIGNS for s in SIZES}
    inputs["mesa6"] = "table:6"
    runs: list[dict[str, object]] = []

    def add(rid: str, inp: str, args: list[str], keep: bool = False) -> None:
        runs.append({"id": rid, "input": inp, "args": args, "keep": keep})

    # A. Main cases (PDFs kept for the Acrobat check).
    for inp in ["Mandala_Pequena", "Llamas_Grande", "mesa6"]:
        add(f"A_{inp}_u3d", inp, [*U3D, "--tol", "0.1"], keep=True)
        add(f"A_{inp}_prc", inp, [*PRC, "--tol", "0.1"], keep=True)

    # B. Tessellation tolerance sweep.
    for inp in ["Llamas_Grande", "Mandala_Pequena", "mesa6"]:
        for tol in [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0]:
            add(f"B_{inp}_u3d_t{tol}", inp, [*U3D, "--tol", str(tol)])
            add(f"B_{inp}_prc_t{tol}", inp, [*PRC, "--tol", str(tol)])

    # C. Decimation sweep at a fine tolerance.
    for red in [0.0, 0.5, 0.75, 0.9]:
        add(
            f"C_Llamas_Grande_u3d_t0.05_r{red}",
            "Llamas_Grande",
            [*U3D, "--tol", "0.05", "--reduce", str(red)],
        )
        add(
            f"C_Llamas_Grande_prc_t0.05_r{red}",
            "Llamas_Grande",
            [*PRC, "--tol", "0.05", "--reduce", str(red)],
        )

    # D. Encoder settings at the finest tolerance.
    t = ["--tol", "0.01"]
    add("D_prc_normals_double", "Llamas_Grande", ["-f", "prc", *t])
    add("D_prc_nonormals_double", "Llamas_Grande", ["-f", "prc", "--no-normals", *t])
    add("D_prc_nonormals_q0.001", "Llamas_Grande", [*PRC, *t])
    add("D_prc_nonormals_q0.01", "Llamas_Grande", ["-f", "prc", "--no-normals", "--quantum", "0.01", *t])
    add("D_u3d_normals_pq1000", "Llamas_Grande", [*U3D, *t])
    add("D_u3d_nonormals_pq1000", "Llamas_Grande", [*U3D, "--no-normals", *t])
    add("D_u3d_normals_pq500", "Llamas_Grande", [*U3D, "--pq", "500", *t])

    # E. Whole batch of the 15 boxes plus the table, both formats, at the recommended tolerance.
    for inp in [*inputs]:
        add(f"E_{inp}_u3d", inp, [*U3D, "--tol", "0.1"])
        add(f"E_{inp}_prc", inp, [*PRC, "--tol", "0.1"])

    out = Path(__file__).resolve().parents[1] / "bench" / "plan.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"inputs": inputs, "runs": runs}, indent=1) + "\n")
    print(out, len(runs), "runs")


if __name__ == "__main__":
    main()
