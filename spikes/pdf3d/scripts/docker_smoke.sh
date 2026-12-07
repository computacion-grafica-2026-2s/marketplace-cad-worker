#!/bin/sh
# Headless reproduction in a clean Ubuntu 24.04 container without GPU, X server or network.
# usage: PLANOS=/path/to/planos scripts/docker_smoke.sh   (after: docker build -t pdf3d-spike spikes/pdf3d)
set -eu
OUT="$(pwd)/out/docker"
mkdir -p "$OUT"
run() { docker run --rm --network none -v "$PLANOS:/planos:ro" -v "$OUT:/out" pdf3d-spike "$@"; }
LLAMAS=/planos/cajas_musicales/Caja_v2_Llamas_Grande_200x140x105.step
MANDALA=/planos/cajas_musicales/Caja_v2_Mandala_Pequena_110x80x65.step
PRC="-f prc --no-normals --quantum 0.001"
for src in "$LLAMAS:llamas" "$MANDALA:mandala" "table:6:mesa6"; do
  path=${src%:*}
  name=${src##*:}
  run build "$path" -o "/out/${name}_u3d.pdf" -f u3d --tol 0.1
  # shellcheck disable=SC2086
  run build "$path" -o "/out/${name}_prc.pdf" $PRC --tol 0.1
done
for f in "$OUT"/*.pdf; do
  b=$(basename "$f")
  if run verify "/out/$b" > "$f.verify.json"; then echo "OK   $b $(wc -c < "$f") bytes"; else echo "FAIL $b"; fi
done
