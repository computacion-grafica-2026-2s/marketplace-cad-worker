#!/bin/sh
# Build and verify the six PDFs for the manual Acrobat Reader checklist (INFORME.md, section 8).
# usage: PLANOS=/path/to/planos scripts/acrobat_set.sh [outdir]
set -eu
OUT=${1:-out/acrobat}
CAJAS="$PLANOS/cajas_musicales"
mkdir -p "$OUT"
PRC="-f prc --no-normals --quantum 0.001"
for src in "$CAJAS/Caja_v2_Mandala_Pequena_110x80x65.step:mandala_pequena" \
           "$CAJAS/Caja_v2_Llamas_Grande_200x140x105.step:llamas_grande" \
           "table:6:mesa_hexagonal_6"; do
  path=${src%:*}
  name=${src##*:}
  uv run pdf3d build "$path" -o "$OUT/${name}_u3d.pdf" -f u3d --tol 0.1 > /dev/null
  # shellcheck disable=SC2086
  uv run pdf3d build "$path" -o "$OUT/${name}_prc.pdf" $PRC --tol 0.1 > /dev/null
done
for f in "$OUT"/*.pdf; do
  if uv run pdf3d verify "$f" > "$f.verify.json"; then echo "OK   $f"; else echo "FAIL $f"; fi
done
