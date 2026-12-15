# Plan: productos paramétricos (medidas libres) + modelo 3D y plano on-demand

Objetivo del profesor: que el usuario mueva **las medidas que quiera** (no tallas fijas) y la web le
muestre **el modelo 3D** de esa medida exacta y, en el PDF de cotización, **el plano** del modelo
pedido. Vale usar CadQuery/build123d (no hace falta Inventor). Las cajas musicales se dejan como
están (modelos estándar; personalización por melodía). Interior y exterior: medidas libres, paso 1 cm.

Este documento es autosuficiente: un agente nuevo (idealmente en una máquina donde SÍ se pueda
instalar y ejecutar build123d/npm, p.ej. local con `uv`/`npm`) puede ejecutarlo sin re-investigar.

---

## 0. Estado actual (diciembre 2025, lo ya hecho)

Repos (org GitHub `computacion-grafica-2026-2s`): `marketplace-backend` (FastAPI+PostgreSQL),
`marketplace-frontend` (Next.js 16), `marketplace-cad-worker` (worker CAD + `tools/` de modelado),
`marketplace-platform` (docs). Desplegado en Railway; CI en GitHub Actions por repo. Mergear a `main`
por squash cuando el CI esté verde; ramas `feature/*`; commits/PRs en español.

Ya MERGEADO:
- **Exterior paramétrico** (`marketplace-cad-worker`, PR #8, en `main`): el generador
  `tools/model-generators/exterior` acepta `largo` (120-300 cm) y `ancho` (90-200 cm) como
  parámetros NUMBER opcionales (hoy paso 10; el usuario quiere **paso 1**). Ver `catalog.py`
  (`NUMERIC_PARAMETERS`, `_validate_numeric`, `numeric_value`, `key` con sufijo `-lNNN-aNNN`),
  `macro.layout`, `furniture.py`, `scripts/generate.py` (exporta STEP).

Hecho pero SIN commitear (en la rama `feat/interior-parametrico-largo-ancho` de `marketplace-cad-worker`,
puede que exista localmente o haya que rehacerlo): el **generador del interior** parametrizado con
`largo` (80-200) y `ancho`/fondo (40-100), paso 1. Archivos tocados: `interior_models/catalog.py`
(mismo patrón que el exterior; `largo`+`ancho` NUMBER opcionales; `PARAMETERS` pasa a solo
`cajon`+`acabado`; `DEFAULT_LARGO=160`, `DEFAULT_ANCHO=60`), `furniture.py` (`DeskDims` gana `depth`;
posiciones Y escalan con `depth_scale`/`sy()`), `assembly.py` (lee largo/ancho; desplaza la silla con
la profundidad), `__init__.py`, `tests/test_catalog.py` (6 combos ENUM, no 18), `tests/test_models.py`
(claves `con-roble` etc.; tamaño por defecto 1600x600), `tests/test_parametric.py` (nuevo),
`scripts/generate.py` (nuevo). **Verificar/rehacer y pasar su CI.**

NO hecho (el corazón de lo que falta): **generación on-demand**. Hoy el 3D son combinaciones ENUM
finitas pre-generadas en S3; una medida libre da 404 y no se ve nada en la web.

---

## 1. Cómo funciona hoy (arquitectura 3D, con rutas exactas)

Flujo pre-generado (combinaciones finitas):

1. **Generadores** `marketplace-cad-worker/tools/model-generators/{interior,exterior}` (build123d):
   `build(params: dict[str,str]) -> (build123d.Compound, labels)`, `PARAMETERS` (ENUM),
   `combinations()`, `key()`. La geometría ya es paramétrica por dentro.
2. **catalog-builder** `marketplace-cad-worker/tools/catalog-builder/`: por cada combinación genera
   GLB + PDF (U3D con plano técnico) + póster y sube a S3 con un manifiesto. Interfaz de grupo en
   `src/catalog_builder/groups/base.py` (Protocol `ModelGroup`: `group`, `template_id`,
   `combinations()`, `build(combination)->BuiltModel(shape: build123d.Compound, part_labels)`).
   Grupos en `groups/{muebles_interior,muebles_exterior,cajas_musicales}.py`. `manifest.py`
   (`model_paths(version,group,key)` -> `catalog/<version>/<group>/<key>.{pdf,glb,jpg}`; `KEY_RE =
   ^[a-z0-9-]+$`, OJO: sin puntos). `pipeline.py` (`build_one`, `_write_artifacts`). `cli.py`
   (`build/verify/upload/list/check-domain`).
3. **Backend** lee el manifiesto de S3:
   - `POST /products/{id}/model` -> `app/modules/configuration/api.py` ->
     `service.model_for_configuration` -> `manifest.find(template_id, catalog_parameters(normalized))`;
     si no hay combinación EXACTA -> **404 MODEL_NOT_AVAILABLE**.
   - Cotización: `app/modules/quotations/calculation.py::_catalog_model` -> mismo `manifest.find`;
     decide PDF por ruta catálogo (S3) vs worker CAD.
   - `app/infrastructure/catalog/manifest.py`: `lookup_key = (template_id, frozenset(parameters.items()))`,
     match EXACTO por strings.
   - `scripts/catalog_domain.py`: **EXIGE que todo parámetro modelado sea ENUM** (lanza
     "is not an ENUM: it has no finite domain"). Copia del dominio en
     `tests/fixtures/catalog_domains.json` (backend) y `tools/catalog-builder/tests/fixtures/catalog_domains.json`
     (cad-worker); `check-domain` las mantiene iguales al seed.
   - `scripts/seed.py` (`CATALOG`): define productos y parámetros (hoy muebles = ENUM).
4. **Frontend**: el visor 3D YA existe y YA reacciona a la configuración del usuario.
   `src/components/viewer3d/` (`ModelViewer`, `ModelPreview`, `QuotationModel`), hook
   `src/lib/catalog/useModelPreview.ts` (llama `POST /products/{id}/model` con la config actual,
   debounced; muestra el GLB). Usado en `ProductView.tsx`. **Si el backend devuelve un modelo para la
   config personalizada, el front YA lo muestra.** El PDF de cotización ya adjunta el plano si el
   backend produce el modelo.

Las 5 ataduras a "combinaciones finitas": (a) dominio ENUM en los generadores y el seed; (b)
`combinations()` cartesiano enumerado; (c) nombres de archivo por `key` (`KEY_RE` sin puntos); (d)
lookup EXACTO en `manifest.find`; (e) publicación batch inmutable a S3 (`upload.ensure_version_is_new`).

---

## 2. Qué construir (on-demand) — fases

### Fase A — Generadores paramétricos (interior y exterior), paso 1
Estado: exterior hecho con paso 10; interior en progreso. Acciones:
- Exterior `catalog.py`: cambiar `NUMERIC_PARAMETERS` paso 10 -> **1** en `largo` y `ancho`.
- Interior: terminar/verificar la rama `feat/interior-parametrico-largo-ancho` (ver sección 0).
  `largo` 80-200, `ancho`(fondo) 40-100, paso 1; `cajon`/`acabado` siguen ENUM.
- Correr en local: `cd tools/model-generators/<g> && uv sync && uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy`.
- `scripts/generate.py --largo X --ancho Y --png` para ver STEP+PNG.
- **Clave canónica para decimales/enteros**: usar el sufijo tipo `-l175-a90` (nunca `.`; para
  decimales usar `p`, p.ej. `175p5`), porque `KEY_RE=^[a-z0-9-]+$`.

### Fase B — Capacidad de generar un modelo suelto on-demand (en el cad-worker)
El backend NO tiene build123d; la generación debe correr donde sí (cad-worker). Construir una función/
servicio reutilizable que, dado `(template_id, params)`, produzca el **GLB** (y opcionalmente el PDF
con plano) usando el generador correcto y el pipeline de meshing/glb/pdf del catalog-builder. Puntos:
- Reutilizar `catalog_builder` (`groups/*`, `model.py`/`model_from_built`, `glb.py`, `pdf.py`,
  `drawing.py`) para un **solo** modelo, no todo el catálogo. Extraer de `pipeline.build_one` la parte
  "build+mesh+glb+pdf" a una función `build_single(template_id, params) -> artefactos`.
- Resolver el `group` por `template_id` (mapa `MODELED_TEMPLATES` en backend `scripts/catalog_domain.py`:
  music-box->cajas_musicales, exterior-study->muebles_exterior, interior-study->muebles_interior).
- Latencia: generar tarda segundos y ~0.9 GB RAM por proceso (OCP/VTK). Hacerlo asíncrono/caché.

### Fase C — Caché on-demand en S3 (para no regenerar)
- Al generar un modelo on-demand, subirlo a S3 bajo una ruta por clave canónica (misma convención
  que el catálogo, p.ej. `catalog/ondemand/<group>/<key>.{glb,pdf,jpg}`), y registrar/consultar su
  existencia antes de regenerar. Mantener verificación size+sha256 como el pipeline actual.
- Decidir si versionar (el catálogo pre-generado es inmutable por versión; el on-demand es por clave).

### Fase D — Backend: fallback a on-demand en vez de 404
- Relajar `scripts/catalog_domain.py`: permitir parámetros NUMBER (rango min/max/paso) para
  interior/exterior; ya no exigir ENUM. Actualizar las copias de `catalog_domains.json` (backend y
  cad-worker) y el `check-domain`.
- `app/modules/configuration/service.py::model_for_configuration`: si `manifest.find` devuelve None y
  el template es "paramétrico", en vez de `ModelNotAvailableError`, disparar la generación on-demand
  (Fase B/C): si el GLB ya está en caché S3 -> presign y devolver; si no -> encolar/generar, y mientras
  responder algo que el front sepa manejar (el hook ya maneja loading/error/unavailable). Definir el
  contrato (¿202 + polling? ¿generación síncrona con timeout?). Lo más simple para demo: generación
  síncrona con timeout y caché; si tarda, el front muestra "Actualizando la vista 3D…".
- Seed del backend (`scripts/seed.py`): cambiar interior y exterior a parámetros NUMBER
  (largo/ancho con min/max/paso, unit cm). Alinear exterior (su seed puede seguir ENUM hoy).
- Flujo de cotización (`calculation.py::_catalog_model`): que el PDF del plano también salga de la
  generación on-demand cuando la combinación no esté pre-generada.
- **Tests del backend a actualizar** (son estrictos): `tests/test_seed.py`, `tests/test_catalog_api.py`,
  `tests/quotations/test_seed_master_data.py`, `tests/fixtures/catalog_domains.json`,
  y lo que valide dominio/combinaciones. (Precedente: ya se actualizaron antes al cambiar el seed.)

### Fase E — Frontend
Probablemente MÍNIMO o nulo: el visor (`useModelPreview` + `ModelViewer`) y el PDF de cotización ya
consumen el modelo. Verificar: que los inputs de largo/ancho sean numéricos con su rango (el
`Configurator`/`ParameterField` ya renderiza NUMBER con min/max/step/slider cuando el parámetro es
NUMBER en el backend); y que el estado "generando" (loading/refreshing) se vea bien en una espera más
larga que la del catálogo pre-hecho. Tests: `catalog.test.tsx`, `viewer3d/*.test.tsx`, e2e.

---

## 3. Restricciones del entorno y verificación
- Este trabajo requiere **ejecutar build123d/VTK (Python) y npm (frontend)**. Hazlo en un entorno con
  red abierta (local con `uv` y `npm`, o un CI que instale todo). El sandbox original NO tenía PyPI/npm.
- Verificar SIEMPRE el CI de cada repo antes de mergear: `gh api repos/computacion-grafica-2026-2s/<repo>/commits/<sha>/check-runs`;
  logs con `gh api .../actions/jobs/<job_id>/logs`. (`gh run` puede no funcionar en algunos entornos.)
- ruff: en el cad-worker, `ruff format --check .` también formatea los bloques ```python de los `.md`.
- Mergear por squash a `main` cuando CI verde.

## 4. Orden recomendado (prioriza lo que el usuario VE)
1. Fase A (generadores interior/exterior paso 1) — acotado, su propio CI.
2. Fase B + C + D del GLB para que el VISOR muestre el modelo personalizado (interior y exterior).
3. Fase D del PDF/plano on-demand en la cotización.
4. Fase E ajustes de front si hacen falta.
Cajas musicales: NO tocar.
