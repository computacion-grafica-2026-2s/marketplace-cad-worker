# Spike: PDF 3D sin Inventor (Linux)

Prueba de concepto: a partir de un STEP o de geometría generada por código, producir un PDF con un
modelo 3D interactivo (anotación `/3D`, U3D o PRC) que Adobe Acrobat Reader de escritorio puede girar.
El informe con inventario, mediciones y recomendación está en [INFORME.md](INFORME.md).

Este directorio es independiente del worker: tiene su propio `pyproject.toml` y `uv.lock`, y no toca
`src/` ni el contrato CAD.

## Cadena

```
STEP ──(build123d/OCP: XCAF, nombres y colores)──┐
                                                  ├─> malla por pieza (BRepMesh, soldado, decimación opcional,
mesa procedural (build123d) ──────────────────────┘    normales con ángulo de pliegue)
      ├─> IDTF ─(IDTFConverter)─> U3D ─┐
      └─> mesh2prc (Asymptote PRC) ─> PRC ─┴─> PDF (pikepdf): anotación 3D + vistas + póster + página de respaldo
                                                  └─ imagen estática: VTK fuera de pantalla (EGL/OSMesa)
```

## Requisitos

- Linux x86-64, Python 3.12 o 3.13 y [uv](https://docs.astral.sh/uv/).
- Para compilar los conversores nativos: `git`, `cmake` ≥ 3.27, compilador C++17 y cabeceras de zlib.
- Sin GPU ni servidor X: VTK usa EGL u OSMesa (paquetes Mesa `libegl1`, `libosmesa6` en Debian/Ubuntu).

## Instalación

```sh
cd spikes/pdf3d
native/build.sh          # descarga y compila IDTFConverter (U3D), mesh2prc y describePRC en native/install/bin
uv sync                  # entorno Python (build123d, OCP, pikepdf, VTK, ...)
```

## Uso

```sh
# STEP -> PDF 3D (PRC recomendado: sin normales y coordenadas redondeadas a 1 µm)
uv run pdf3d build /ruta/Caja_v2_Llamas_Grande_200x140x105.step -o out/llamas.pdf \
    -f prc --tol 0.1 --no-normals --quantum 0.001

# STEP -> PDF 3D con U3D
uv run pdf3d build /ruta/Caja_v2_Mandala_Pequena_110x80x65.step -o out/mandala.pdf -f u3d --tol 0.1

# Geometría procedural (mesa hexagonal con 6 taburetes) -> PDF 3D
uv run pdf3d build table:6 -o out/mesa6.pdf -f prc --no-normals --quantum 0.001

# Comprobar la estructura sin Acrobat (anotación /3D, U3D/PRC, vistas, póster, página 2, tamaño)
uv run pdf3d verify out/llamas.pdf --max-mb 3.5

# Imagen de detalle para juzgar la pérdida por teselado
uv run pdf3d render /ruta/modelo.step -o out/detalle.png --tol 0.5 --view Frontal --zoom 2.5
```

Opciones de `build`: `--tol` (flecha de teselado, mm), `--ang` (rad), `--reduce` (fracción de triángulos
eliminados por decimación), `--crease` (ángulo de pliegue), `--no-normals`, `--pq` (calidad de posición
U3D), `--quantum` (redondeo de coordenadas PRC), `--keep-artwork` (guarda el `.u3d`/`.prc`).

## Mediciones

```sh
uv run python scripts/make_plan.py                      # regenera bench/plan.json
PLANOS=/ruta/a/planos uv run pdf3d bench bench/plan.json out/bench
uv run python scripts/report_tables.py out/bench/results.jsonl > bench/tables.md
uv run python scripts/detail_montage.py /ruta/Llamas_Grande.step out/montaje.png 0.01 0.1 0.2 0.5 1.0
```

Cada corrida va en su propio proceso; la memoria es el pico de RSS del árbol de procesos (muestreado con
psutil cada 50 ms). `bench/results.jsonl` y `bench/tables.md` son los resultados usados en el informe.

## PDF para la revisión en Acrobat

```sh
PLANOS=/ruta/a/planos scripts/acrobat_set.sh      # 6 PDF verificados en out/acrobat/
```

La lista de comprobación está en la sección 8 de [INFORME.md](INFORME.md).

## Pruebas

```sh
uv run pytest        # soldado, pliegues y mesa procedural -> PDF U3D/PRC -> verify
uv run ruff check . && uv run ruff format --check .
```

## Reproducción limpia (Docker Ubuntu 24.04, sin GPU, sin X, sin red)

```sh
docker build -t pdf3d-spike spikes/pdf3d
cd spikes/pdf3d && PLANOS=/ruta/a/planos scripts/docker_smoke.sh   # construye y verifica 6 PDF en out/docker/
```

El runtime U3D exige la locale `en_US.UTF-8` (la imagen la genera); sin ella `IDTFConverter` termina con
`Exit code = 80000000`.

## Qué no se sube al repositorio

`.gitignore` excluye `out/`, los PDF, U3D, PRC, IDTF y STEP, y los fuentes y binarios nativos
(`native/src`, `native/build`, `native/install`). Los PDF de prueba se regeneran con los comandos de arriba.

## Licencias de las dependencias

| Componente | Uso | Licencia |
| --- | --- | --- |
| build123d 0.14.0 | lectura STEP con nombres/colores, mesa procedural | Apache-2.0 |
| cadquery-ocp 8.0.1.1 (OCCT 8.0) | B-rep, teselado | Apache-2.0 (bindings); OCCT LGPL-2.1 con excepción |
| numpy, scipy | mallas | BSD-3-Clause |
| fast-simplification 0.2.0 | decimación | MIT |
| VTK 9.6 | imagen estática fuera de pantalla | BSD-3-Clause |
| pikepdf 10.18 (qpdf) | escritura del PDF | MPL-2.0 (qpdf: Apache-2.0) |
| Pillow 13 | JPEG del póster | MIT-CMU |
| pypdf 7.3 (dev) | verificación independiente | BSD-3-Clause |
| psutil 7.2 | medición de memoria | BSD-3-Clause |
| u3d 1.5.2 (alemuntoni, fork de MeshLab) → `IDTFConverter` | IDTF a U3D (programa aparte) | Apache-2.0 |
| Asymptote `prc/` → `mesh2prc`, `describePRC` | escritura y lectura PRC | LGPL-3.0-or-later |
