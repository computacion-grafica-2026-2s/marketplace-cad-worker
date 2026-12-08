"""Turn bench results (results.jsonl) into the Markdown tables pasted into INFORME.md.

usage: python scripts/report_tables.py out/bench/results.jsonl > bench/tables.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

LIMIT = 3.5 * 1024 * 1024


def kb(n: object) -> str:
    return f"{int(n) / 1024:,.0f}".replace(",", ".")  # type: ignore[call-overload]


def row(cells: list[object]) -> str:
    return "| " + " | ".join(str(c) for c in cells) + " |"


def main() -> int:
    rows = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines() if line.strip()]
    by_id = {r["id"]: r for r in rows}
    errors = [r for r in rows if "error" in r]
    out: list[str] = []

    def table(title: str, ids: list[str], label: dict[str, str] | None = None) -> None:
        out.append(f"### {title}\n")
        out.append(
            row(
                [
                    "Caso",
                    "Formato",
                    "Triángulos",
                    "Artefacto 3D (KB)",
                    "PDF (KB)",
                    "< 3,5 MB",
                    "Tiempo de pared (s)",
                    "Teselado (s)",
                    "U3D/PRC (s)",
                    "RAM pico (MB)",
                ]
            )
        )
        out.append(row(["---"] * 10))
        for rid in ids:
            r = by_id.get(rid)
            if r is None or "error" in r:
                out.append(row([rid, "ERROR", "", "", "", "", "", "", "", ""]))
                continue
            name = (label or {}).get(rid, rid)
            out.append(
                row(
                    [
                        name,
                        r["fmt"].upper(),
                        f"{r['triangles']:,}".replace(",", "."),
                        kb(r["artwork_bytes"]),
                        kb(r["pdf_bytes"]),
                        "sí" if r["pdf_bytes"] < LIMIT else "NO",
                        r["wall_s"],
                        r["t_load_mesh"],
                        r["t_artwork"],
                        r["peak_tree_rss_mb"],
                    ]
                )
            )
        out.append("")

    main_ids = [r["id"] for r in rows if r["id"].startswith("A_")]
    table("A. Casos principales (tolerancia 0,1 mm)", main_ids)
    for inp in ["Llamas_Grande", "Mandala_Pequena", "mesa6"]:
        ids = [r["id"] for r in rows if r["id"].startswith(f"B_{inp}_")]
        ids.sort(key=lambda i: (i.split("_")[-2], float(i.split("_t")[-1])))
        table(f"B. Curva tolerancia contra tamaño: {inp}", ids)
    table(
        "C. Decimación (Llamas Grande, tolerancia 0,05 mm)",
        [r["id"] for r in rows if r["id"].startswith("C_")],
    )
    table(
        "D. Ajustes del codificador (Llamas Grande, tolerancia 0,01 mm)",
        [r["id"] for r in rows if r["id"].startswith("D_")],
    )

    e_rows = [r for r in rows if r["id"].startswith("E_") and "error" not in r]
    out.append("### E. Lote completo (15 cajas + mesa, tolerancia 0,1 mm)\n")
    out.append(
        row(
            [
                "Formato",
                "Archivos",
                "PDF mín. (KB)",
                "PDF máx. (KB)",
                "Todos < 3,5 MB",
                "Tiempo total (s)",
                "RAM pico máx. (MB)",
            ]
        )
    )
    out.append(row(["---"] * 7))
    for fmt in ["u3d", "prc"]:
        rs = [r for r in e_rows if r["fmt"] == fmt]
        if not rs:
            continue
        sizes = [r["pdf_bytes"] for r in rs]
        out.append(
            row(
                [
                    fmt.upper(),
                    len(rs),
                    kb(min(sizes)),
                    kb(max(sizes)),
                    "sí" if max(sizes) < LIMIT else "NO",
                    round(sum(r["wall_s"] for r in rs), 1),
                    max(r["peak_tree_rss_mb"] for r in rs),
                ]
            )
        )
    out.append("")
    out.append(row(["Entrada", "Triángulos", "U3D PDF (KB)", "PRC PDF (KB)"]))
    out.append(row(["---"] * 4))
    for inp in sorted({r["input"] for r in e_rows}):
        u = next((r for r in e_rows if r["input"] == inp and r["fmt"] == "u3d"), None)
        p = next((r for r in e_rows if r["input"] == inp and r["fmt"] == "prc"), None)
        tri = (u or p or {}).get("triangles", "")
        out.append(
            row(
                [
                    inp,
                    f"{tri:,}".replace(",", "."),
                    kb(u["pdf_bytes"]) if u else "",
                    kb(p["pdf_bytes"]) if p else "",
                ]
            )
        )
    out.append("")
    if errors:
        out.append("### Errores\n")
        for r in errors:
            out.append(f"- {r['id']}: {r['error'][-200:]}")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
