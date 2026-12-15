# Handoff — Parte (1): parametrización de medidas libres (interior + exterior, paso 1 cm)

Este documento es el estado exacto para **continuar la Parte (1)** en una sesión nueva con **red abierta
(OPEN_INTERNET)**, donde SÍ se pueda `uv sync` (instalar build123d/VTK) y correr pytest/ruff/mypy.

Contexto general del proyecto: ver `docs/PLAN-parametrico-ondemand.md` (está en la rama
`docs/plan-parametrico-ondemand`, aún no en `main`). El trabajo se divide en 4 partes, en este orden:
**(1) parametrización** (ESTA), (2) front (slider/campos numéricos), (3) modelo 3D on-demand, (4) PDF/plano
on-demand. No tocar las cajas musicales.

## Mapeo de parámetros del interior (CONFIRMADO por el usuario)

| Parámetro | Significado | Eje | Tipo | Dominio | Por defecto |
|---|---|---|---|---|---|
| `largo` | ancho del escritorio | X | NUMBER (cm) | 80–200, paso 1 | 160 |
| `ancho` | fondo/profundidad del escritorio | Y | NUMBER (cm) | 40–100, paso 1 | 60 |
| `cajon` | — | — | ENUM | sin / con | — |
| `acabado` | — | — | ENUM | roble / nogal / blanco | — |

Exterior (ya existía paramétrico, PR #8 en `main`): `largo` 120–300 y `ancho` 90–200; solo cambia el paso 10 → 1.

## Lo YA hecho y pusheado (rama `feature/generadores-paso-1`, commit "Fase A: ...")

Código escrito pero **NO ejecutado** (el sandbox anterior estaba en INTEGRATIONS_ONLY, sin PyPI, no se pudo
instalar build123d). Hay que verificarlo con pytest/ruff/mypy y, si algo falla, corregirlo.

- `tools/model-generators/exterior/src/exterior_models/catalog.py`: `NUMERIC_PARAMETERS` paso 10 → **1**.
- `tools/model-generators/exterior/tests/test_parametric.py`: aserción del dominio y caso de paso
  (`125` dejó de ser inválido con paso 1; se usa `125.5` → "multiple of 1").
- Interior (`tools/model-generators/interior/`), reescrito al patrón del exterior:
  - `src/interior_models/catalog.py`: `PARAMETERS` = solo `cajon`+`acabado`; `NUMERIC_PARAMETERS`
    = `largo (80,200,1)`, `ancho (40,100,1)`; `DEFAULT_LARGO=160`, `DEFAULT_ANCHO=60`;
    `validate`, `numeric_value`, `key` con sufijo `-lNNN-aNNN` (decimales con `p`); `PARAMETER_LABELS`
    (4 entradas) y `OPTION_LABELS` (solo los 2 ENUM).
  - `src/interior_models/furniture.py`: `DeskDims` gana `depth` (default 600 mm) y el método `sy(y)` que
    escala las coordenadas Y (escritas para `REF_DEPTH=600`) a la profundidad pedida; el tablero usa
    `half_depth`; patas/largueros/cajón/silla usan `d.sy(...)`. Las funciones de la silla reciben `d`.
  - `src/interior_models/assembly.py`: lee `largo`/`ancho` numéricos (o los defaults), construye
    `DeskDims(width, depth)`, pasa `dims` a las funciones de silla, `root.label` incluye medidas.
  - `src/interior_models/__init__.py`: exporta `NUMERIC_PARAMETERS`, `numeric_value`,
    `DEFAULT_LARGO`, `DEFAULT_ANCHO`.
  - `tests/test_catalog.py`, `tests/test_models.py` (6 combos, tamaño por defecto 1600×600),
    `tests/test_parametric.py` (nuevo), `tests/conftest.py`, `pyproject.toml` (marker "6 combinations"),
    `scripts/generate.py` (nuevo, STEP + `--png`), `scripts/preview.py`, `README.md`.

## Lo que FALTA en la Parte (1) — el catalog-builder del mismo repo (aún NO tocado)

El cambio del interior rompe el **catalog-builder** porque está acoplado a "interior = 18 combos ENUM con
parámetro `ancho`". Hay que actualizarlo EN EL MISMO PR para que su CI pase:

1. `tools/catalog-builder/tests/fixtures/catalog_domains.json`: la entrada `interior-study` debe pasar a
   `parameters: {cajon:[sin,con], acabado:[roble,nogal,blanco]}`, `combinations: 18 → 6`. (El `builder_domain`
   construye el dominio solo con los parámetros que aparecen en `combinations()`, que ahora son 2 ENUM; los
   numéricos no se enumeran, igual que en el exterior.) Regenerar con `uv run catalog-builder list --json`
   o `check-domain`, byte a byte (ver README del catalog-builder).
2. `tools/catalog-builder/tests/test_domain.py`: varios asserts asumen interior=18 y parámetro `ancho`
   (p. ej. `test_list_json...` compara el dict completo del interior; el total "69 combinations" pasa a 57;
   `test_value_order...` usa `["ancho"]`; `test_check_domain_reports_what_the_other_file_lacks` borra `cajon`).
   Actualizar a los nuevos valores (interior 6, total 15+6+36 = **57**).
3. `tools/catalog-builder/tests/test_muebles_interior.py`: `CASES` usan `ancho` 120/140/160 como width ENUM;
   `key_of` junta `ancho-cajon-acabado`; asserts de 18 combos y `set(params)=={ancho,cajon,acabado}`.
   Reescribir: las combinaciones ENUM ahora son `{cajon,acabado}` (clave `con-roble`, etc.); para probar
   medidas, pasar `largo`/`ancho` numéricos explícitos en los `CASES` del end-to-end si se quiere cubrir tamaño.
4. `tools/catalog-builder/src/catalog_builder/groups/muebles_interior.py`: el docstring dice "18 combinations";
   el adaptador en sí ya es genérico (usa `interior.combinations()`/`key()`/`build()`), no requiere cambio de
   lógica, solo el comentario. Verificar que `option_labels`/`parameter_labels` nuevos no rompan el PDF/drawing
   (eso es materia de la Parte 4; para la Parte 1 basta con que los tests de dominio y del grupo pasen).

## Verificación requerida ANTES de abrir/mergear el PR

Desde `tools/model-generators/exterior`, `tools/model-generators/interior` y `tools/catalog-builder`:

```
uv sync            # interior/exterior; catalog-builder puede necesitar --group con U3D, ver su README
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

Extra útil: `uv run python scripts/generate.py --largo 180 --ancho 70 --png` (interior) para ver que la
geometría a medida se construye y se ve razonable.

Nota ruff del repo: `ruff format --check .` del cad-worker también formatea los bloques ```python de los
`.md`; si se tocan READMEs, mantener esos bloques formateados.

## Cierre de la Parte (1)

Cuando todo esté verde en local y en el CI de GitHub Actions del repo `marketplace-cad-worker`, abrir el PR
(en español) desde `feature/generadores-paso-1` hacia `main`, verificar el CI y mergear por squash. Luego
avisar al usuario que la Parte (1) quedó lista, antes de pasar a la Parte (2) (front).

Borrar este archivo de handoff en el mismo PR (o dejarlo si se prefiere como registro).
