# catalog-builder

Herramienta de build del catálogo de modelos 3D (contrato: `CONTRATO_CATALOGO_3D.md`). En **un solo proceso** genera,
para cada combinación de cada grupo, los artefactos que consume la plataforma y los sube al bucket S3:

```
fuentes (STEP o código) ─> mallas por pieza ─┬─> IDTF ─> U3D ─> PDF 3D (4 vistas + póster)   catalog/<versión>/<grupo>/<clave>.pdf
 (build123d / OCP)        (0,1 mm, sin        ├─> GLB (un nodo por pieza, material PBR)       catalog/<versión>/<grupo>/<clave>.glb
                           decimación)        └─> póster JPEG (VTK fuera de pantalla)         catalog/<versión>/<grupo>/<clave>.jpg
                                                  manifest.json + catalog/current.json (último)
```

Nace del spike `spikes/pdf3d/` (que sigue intacto). Solo existe el camino **U3D**; no hay PRC ni `mesh2prc`.
Producción nunca genera modelos: solo busca en el manifiesto.

## Uso

```sh
cd tools/catalog-builder
native/build.sh                 # compila IDTFConverter en native/install/bin (git, cmake>=3.27, g++, zlib)
uv sync                         # entorno Python (3.13, bloqueado en uv.lock)

uv run catalog-builder list                                   # combinaciones por grupo
uv run catalog-builder list --json                            # dominio de todos los grupos (JSON)
uv run catalog-builder check-domain --domains otro.json       # cruce con el dominio del backend
uv run catalog-builder build --group all --out out \
    --sources /ruta/planos/cajas_musicales                    # cajas (STEP) + muebles_exterior y muebles_interior (código) en un manifiesto
uv run catalog-builder verify --out out                       # comprobación sin red
S3_ENDPOINT=... S3_BUCKET=... S3_ACCESS_KEY_ID=... S3_SECRET_ACCESS_KEY=... S3_REGION=... \
    uv run catalog-builder upload --out out
```

### Comandos

| Comando | Qué hace |
| --- | --- |
| `build --group <g[,g]\|all> --out <dir> [--tolerance 0.1] [--jobs N] [--sources <ruta\|s3://>] [--version V]` | Genera PDF, GLB, póster y manifiesto. `all` son los grupos de producción (no incluye `demo`). Si falla **cualquier** combinación termina con código 1 y no escribe manifiesto ni `current.json`; además borra al empezar el `current.json` que hubiera en `--out`, para que `upload` nunca publique un build anterior por error. |
| `verify --out <dir>` | Lee `current.json` y el manifiesto, valida el esquema, comprueba tamaños y sha256, verifica cada PDF (anotación 3D, U3D, vistas, póster, piezas y caras iguales al manifiesto) y cada GLB (nombres de nodo, colores, normales, triángulos, máximo 2 niveles). |
| `upload --out <dir> [--retries 4]` | Comprueba que `catalog/<versión>/` **no exista** en el bucket (versión inmutable; si existe, aborta sin escribir nada), sube PDF, GLB y póster de cada modelo, luego `manifest.json` y **al final** `catalog/current.json`. |
| `list [--group ...] [--json]` | Muestra las combinaciones (clave y parámetros) de cada grupo. Con `--json` imprime el dominio (ver más abajo). |
| `check-domain --domains <archivo.json>` | Compara el dominio del builder con otro archivo del mismo formato. 0 si coinciden, 1 si hay diferencias o no existe el archivo, 2 si el archivo no es un dominio válido. |

Códigos de salida: 0 correcto, 1 fallo de build, verificación o subida, 2 error de uso o de configuración.

### Variables de entorno

| Variable | Uso |
| --- | --- |
| `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION` | `upload` y `--sources s3://`. Nunca se imprimen; si falta alguna, el error solo nombra la variable. |
| `CATALOG_SOURCES_DIR` | Carpeta de fuentes cuando no se pasa `--sources`. |
| `CATALOG_GIT_SHA` | Commit para la versión (7 primeros caracteres). Obligatoria donde no hay `git` (Docker, CI). |
| `CATALOG_IDTF_CONVERTER` | Ruta de `IDTFConverter` (por defecto `native/install/bin/IDTFConverter` o el del `PATH`). |

### Fuentes

`--sources <ruta>` apunta a la carpeta con los archivos del grupo (p. ej. `planos/cajas_musicales`). Si `<ruta>/<grupo>` existe se usa esa
subcarpeta, de modo que una carpeta madre sirve para varios grupos. `--sources s3://` descarga `sources/<grupo>/` del bucket
(`S3_BUCKET`) a un directorio temporal; no admite otro bucket ni prefijo. Solo se descargan archivos planos directamente bajo
`sources/<grupo>/`; una clave con segmento `.` o `..`, segmentos vacíos (`//`), barra invertida o fuera de ese prefijo aborta el build
(los marcadores de carpeta y las subcarpetas se ignoran). `muebles_exterior` no usa fuentes: su geometría sale del código.

### Versión y subida

La versión es `YYYYMMDDTHHMMSSZ-<sha7>` (hora UTC del build y commit). Con `--version` se fija explícitamente (de ella salen
`generated_at` y `generator.git_sha`). La subida lee cada objeto de vuelta y compara tamaño y sha256 antes de seguir; reintenta
errores transitorios con espera exponencial (1, 2, 4, 8 s, tope `--retries`) y no reintenta errores fatales (credenciales, bucket inexistente).
Si algo falla, `current.json` no se toca. Las versiones son inmutables y no se borran: la limpieza es manual. Una subida interrumpida deja un
prefijo parcial; como `upload` se niega a escribir sobre un prefijo existente, hay que repetir el `build` (versión nueva) y subir de nuevo.
`upload` exige que `current.json` apunte exactamente a `catalog/<versión>/manifest.json` (versión con formato válido).

**Un manifiesto parcial reemplaza al anterior.** `build --group cajas_musicales` genera un manifiesto que solo contiene las cajas; si se
publica, el backend perdería los demás grupos. Para publicar siempre se debe construir `all` (o la lista completa de grupos).

## Formatos generados

- **PDF (plano técnico + modelo 3D)** (`catalog_builder/drawing.py`, `pdf.py`). Hojas A4 apaisadas, en este orden:
  1. **Plano general**: vista frontal, superior y lateral izquierda en primer diedro (ISO 128 / NTC 1777), a una escala normalizada
     (ISO 5455) elegida para que quepan, con las cotas generales (largo X, fondo Y, alto Z) dibujadas como vectores; vista isométrica sin
     escala; configuración elegida (etiquetas en español de cada grupo: `product_name`, `parameter_labels`, `option_labels`); notas y
     cuadro de rotulación (producto, plantilla y clave, escala, unidades, proyección, versión del catálogo, fecha, hoja N de M).
  2. **Lista de piezas**: una fila por tipo de pieza (las iguales se cuentan), con cantidad, subensamble, envolvente X x Y x Z en mm, color
     y códigos de las piezas.
  3. **Despiece**: una vista acotada por tipo de pieza (mirando a lo largo de su dimensión menor), cada una con su escala, 8 por hoja.
  4. **Modelo 3D**: U3D (ECMA-363) con IDTFConverter, anotación `/3D` con pikepdf (ISO 32000-1 §13.6), vistas Isometrica, Frontal,
     Superior y Lateral, árbol de modelo abierto. Tolerancia por defecto 0,1 mm, sin decimación. Verificado en Acrobat Reader durante el
     spike (`spikes/pdf3d/INFORME.md`, sección 8.1).

  Las vistas ortogonales se renderizan con VTK en proyección paralela (caras claras con el color de la pieza, aristas y siluetas en
  negro) a 4 px por punto, de modo que cada píxel corresponde a una medida exacta en mm y las cotas se dibujan encima en su sitio. Todas
  las medidas salen de las mallas del modelo (envolvente alineada a los ejes); no se estima nada. Las hojas del plano se ven en
  cualquier visor de PDF; solo la última hoja necesita Acrobat. `verify` exige el plano (`drawing_general_sheet`, `drawing_views_named`,
  `drawing_parts_list`, `drawing_before_3d_page`). Tamaño medido: 131 KB a 389 KB por PDF en las 54 combinaciones del exterior y del
  interior (límite 3,5 MB).
- **GLB** (`catalog_builder/glb.py`): ver la justificación en el docstring del módulo. Resumen: `pygltflib` escribe las mismas mallas del PDF
  (no se vuelve a teselar), un nodo por pieza con el nombre exacto, un material PBR por pieza (`baseColorFactor` = color, metallic 0,
  roughness 0,7), normales por vértice, índices de 16 bits cuando caben, y como máximo dos niveles (grupo > pieza; el STEP con más niveles se
  aplana al primer nivel). Convención glTF (sección «GLB conventions» del contrato de la plataforma): **metros** y **Y arriba**. Un punto CAD
  `(x, y, z)` en mm pasa a `(x, z, -y)·0,001` (rotación propia: se conserva el orden de las caras); se escalan POSITION y su `min`/`max`, las
  normales no. `asset.extras` declara `units = "m"` y `source_units = "mm"`. `verify` comprueba ambas marcas y que la dimensión mayor esté entre
  5 mm y 50 m (detecta un GLB escrito en mm). El PDF 3D conserva los milímetros del CAD. **Sin compresión** Draco ni meshopt: cualquier visor lo abre sin decodificadores y el tamaño ya cumple.
- **Póster**: JPEG 1600×1100 (la misma imagen va dentro del PDF).

## Cómo añadir un grupo

1. Crear `src/catalog_builder/groups/<grupo>.py` con una clase que cumpla el protocolo `ModelGroup` de `groups/base.py`:

   ```python
   class MiGrupo:
       group = "mi_grupo"  # carpeta en el bucket: [a-z][a-z0-9_]*
       template_id = "mi-plantilla"  # id de la plantilla del producto

       def __init__(self, sources_dir: Path | None = None) -> None: ...

       def combinations(self) -> Sequence[Combination]:
           # Combination(params={"forma": "rectangular", "capacidad": "6"}, key="rectangular-6"); todo cadenas
           ...

       def build(self, combination: Combination) -> BuiltModel:
           # BuiltModel(shape=<build123d.Compound>, part_labels={"Base_Mesa": "Base de la mesa"})
           ...
   ```

2. Registrarlo en `groups/__init__.py`: una línea en `GROUPS` (más su `import`).
3. Reglas que el núcleo comprueba y convierte en error de esa combinación (`BuildError`): hijos del `Compound` con `label` (solo
   `[A-Za-z0-9_-]`), nombres de pieza únicos y distintos de los de los subgrupos, un `part_labels` con exactamente las piezas, mallas no
   vacías, claves `[a-z0-9-]`, claves y parámetros sin duplicados, valores de `params` siempre cadenas (números como `"1200"`).
   Los colores se toman del `color` de la pieza (o de su ensamblaje padre). Unidades de entrada: milímetros (el GLB sale en metros).
4. Escribir un test con geometría diminuta generada en el propio test (ver `tests/test_groups.py`); sin STEP ni red.

El grupo `demo` (`groups/demo.py`: una caja o un cilindro con una perilla, 2 combinaciones) sirve de plantilla y se usa en CI.
`groups/muebles_interior.py` sigue el mismo patrón sobre `interior_models` (`tools/model-generators/interior`).
`groups/muebles_exterior.py` es un ejemplo de adaptador de un generador externo: implementa `ModelGroup` sobre el paquete
`exterior_models` (`tools/model-generators/exterior`, dependencia de ruta en `pyproject.toml`), traduce `ValueError` a `BuildError` y quita de
`part_labels` las etiquetas de los subensamblajes (`Taburete_N`), porque el manifiesto lista solo las piezas.

## Dominio del catálogo y cruce con el backend
`catalog-builder list --json` imprime el dominio de todos los grupos de producción (`demo` no entra), con este formato estable
(plantillas ordenadas, valores ENUM como cadenas en el orden del dominio):
```json
{
  "interior-study": {
    "group": "muebles_interior",
    "parameters": {"cajon": ["sin", "con"], "acabado": ["roble", "nogal", "blanco"]},
    "numeric": {
      "largo": {"min": 80, "max": 200, "step": 1, "unit": "cm"},
      "ancho": {"min": 40, "max": 100, "step": 1, "unit": "cm"}
    },
    "combinations": 6
  }
}
```
Cada plantilla lleva, además de los parámetros ENUM, una sección `numeric` con los parámetros continuos (NUMBER) `largo`/`ancho`:
rango inclusivo (`min`/`max`), paso de la rejilla (`step`) y unidad (`unit`, siempre `cm`); es `{}` en los grupos sin números (las cajas
musicales). `combinations` sigue siendo solo el producto de los valores ENUM: los números son continuos y no multiplican el conteo.
Es el mismo formato que produce el backend con `scripts/catalog_domain.py`. `catalog-builder check-domain --domains <archivo.json>` compara
el dominio del builder con otro archivo de ese formato: termina con 0 si coinciden y con 1 si no, con un informe de las plantillas,
los parámetros y los valores que faltan o sobran en cada sentido (y avisa, sin fallar, si solo cambia el orden de los valores).

**Snapshot.** `tests/fixtures/catalog_domains.json` guarda el dominio actual (cajas 15, exterior 36, interior 6) y una prueba exige que
`list --json` coincida byte a byte. Un cambio de dominio rompe esa prueba, así que el cambio queda visible en el diff del PR. Para regenerarlo:
```sh
cd tools/catalog-builder
uv run catalog-builder list --json > tests/fixtures/catalog_domains.json
git diff tests/fixtures/catalog_domains.json   # revisar que el cambio es el esperado
```
**Lista de comprobación al cambiar el dominio** (la sincronización con el backend es manual; el backend guarda su propia copia del snapshot):
1. Cambiar el generador (`tools/model-generators/...`) o el grupo, y regenerar el snapshot como arriba.
2. En este repo: `uv run pytest tests/test_domain.py` en verde.
3. Copiar `tests/fixtures/catalog_domains.json` a la copia del backend (misma ruta que use su prueba de dominio) y abrir el PR del backend
   con el seed y las fórmulas actualizados.
4. Comprobar el cruce en ambos sentidos: `catalog-builder check-domain --domains <salida de scripts/catalog_domain.py del backend>`
   debe terminar con 0.
5. Fusionar ambos PRs antes de publicar un catálogo nuevo (workflow `Catalog`); si no, el backend responderá que el producto no tiene modelo.

## Servicio HTTP on-demand (GLB a medida)

Cuando el usuario pide una medida libre que no es una combinación pre-generada, el backend no tiene build123d: se lo pide a este
servicio, que vive en el cad-worker. El servicio genera **solo el GLB** de la medida exacta (el PDF/plano on-demand es una tarea
posterior), lo cachea en S3 y devuelve su clave. Un GLB on-demand se guarda bajo `catalog/ondemand/<grupo>/<clave>.glb` (clave canónica del
generador, con el sufijo numérico `-lNNN-aNNN`), fuera del prefijo inmutable `catalog/<versión>/` del catálogo pre-generado.

```sh
uv run catalog-ondemand-service      # o: uv run python -m catalog_builder.service
```

Módulos: `catalog_builder/ondemand.py` (`build_single(template_id, params)` -> GLB en memoria, resuelve el grupo por `template_id` con una
lista blanca que **excluye `music-box`**), `catalog_builder/ondemand_cache.py` (puerto `ObjectStore` con `S3ObjectStore` real y un
`InMemoryObjectStore` para las pruebas; `get_or_build` comprueba tamaño+sha256 antes de reutilizar y verifica el read-back al subir) y
`catalog_builder/service/` (app FastAPI).

### Endpoints

| Método y ruta | Credencial | Cuerpo | Respuesta |
| --- | --- | --- | --- |
| `GET /health` | no | — | `{"status": "ok"}` |
| `POST /ondemand/model` | `Authorization: Bearer <ONDEMAND_API_KEY>` | `{"template_id": "interior-study", "parameters": {"cajon": "con", "acabado": "roble", "largo": "175", "ancho": "90"}}` | `{"key", "group", "glb_path", "cached", "parts"}` |

Ejemplo de respuesta 200:

```json
{
  "key": "con-roble-l175-a90",
  "group": "muebles_interior",
  "glb_path": "catalog/ondemand/muebles_interior/con-roble-l175-a90.glb",
  "cached": false,
  "parts": [{"name": "Tablero_Escritorio", "label": "Tablero del escritorio"}]
}
```

`cached` es `true` cuando el GLB ya estaba en S3 (no se reconstruye) y `false` cuando se acaba de generar y subir. `glb_path` es la clave del
objeto en el bucket (el backend la firma antes de dársela al visor). Errores con mensajes seguros (sin rutas ni secretos): `401` sin
credencial o con una inválida, `404` plantilla desconocida o `music-box`, `400` parámetros inválidos, `500` fallo de build, `502` el
almacenamiento no responde.

### Variables de entorno del servicio

| Variable | Valor por defecto | Uso |
| --- | --- | --- |
| `ONDEMAND_API_KEY` | obligatoria | Credencial Bearer compartida con el backend. Nunca se imprime. |
| `ONDEMAND_TEMPLATE_ALLOWLIST` | `exterior-study,interior-study` | Plantillas que acepta. No puede contener `music-box`. |
| `ONDEMAND_TOLERANCE` | `0.1` | Deflexión del teselado en mm. |
| `ONDEMAND_HOST` | `0.0.0.0` | Dirección de escucha de uvicorn. |
| `ONDEMAND_PORT` / `PORT` | `8081` | Puerto de escucha. Prioridad: `ONDEMAND_PORT` si está, si no `PORT` (la que inyecta Railway), si no `8081`. Así un `ONDEMAND_PORT` explícito manda y en Railway el servicio escucha en el puerto que asigna la plataforma. |
| `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION` | obligatorias | Bucket de la caché on-demand (mismas que `upload`). |

### Despliegue en Railway

El servicio on-demand se despliega como un servicio aparte en Railway. Railway **no** permite elegir
un «target stage» de un Dockerfile multi-etapa (ni por UI ni por variable): siempre construye la
**última** etapa. En el Dockerfile principal (`tools/catalog-builder/Dockerfile`) la última etapa es
`runtime` (el CLI `catalog-builder`, que usan el CI y el workflow del catálogo), así que Railway no
puede desplegar su etapa `ondemand` directamente.

Por eso existe un Dockerfile dedicado, **`tools/catalog-builder/Dockerfile.ondemand`**, cuya **última
(y única efectiva) etapa es el servicio on-demand**: reproduce tal cual las etapas `u3d-builder` +
`base` + `ondemand` del Dockerfile principal (sin `test` ni `runtime`), con las mismas imágenes base
fijadas por digest y el mismo orden de capas, de modo que el resultado es idéntico a
`docker build --target ondemand` del Dockerfile principal pero sin necesitar `--target`. Su
`ENTRYPOINT` (`catalog-ondemand-service`) arranca el servicio HTTP directamente. El Dockerfile
principal no cambia (`runtime` sigue siendo su última etapa / target por defecto).

**Build context y rutas.** El build context de Railway es siempre el **Root Directory** del servicio,
y `RAILWAY_DOCKERFILE_PATH` es **relativo a ese Root Directory** (no a la raíz del repo). El
`Dockerfile.ondemand` copia `model-generators/exterior`, `model-generators/interior` y `catalog-builder`
con rutas relativas a `tools/`, así que el build context tiene que ser `tools/`. La combinación
correcta en el servicio de Railway es:

| Ajuste de Railway | Valor |
| --- | --- |
| **Root Directory** (Settings → Source) | `tools` |
| **`RAILWAY_DOCKERFILE_PATH`** (variable de servicio) | `catalog-builder/Dockerfile.ondemand` |

Con esa combinación el build context es `tools/` (incluye `tools/model-generators/exterior` e
`interior`) y Railway encuentra el Dockerfile en `tools/catalog-builder/Dockerfile.ondemand`. **No**
pongas la ruta completa `tools/catalog-builder/Dockerfile.ondemand` en la variable cuando el Root
Directory ya es `tools`: se duplicaría el prefijo (`tools/tools/...`) y el build fallaría. Tampoco
dejes el Root Directory en la raíz del repo: entonces el context sería la raíz y los `COPY
model-generators/...` del Dockerfile no encontrarían nada.

**Health check (opcional).** En Settings → Health Check puedes poner el path `/health` (responde
`{"status": "ok"}` sin credencial); es opcional, Railway despliega igual sin configurarlo.

El servicio escucha en el puerto que Railway inyecta como `PORT` (no hace falta configurarlo:
`service/__main__.py` toma `ONDEMAND_PORT` si está, si no `PORT`, si no `8081`). Expone `GET /health`
(sin auth) y `POST /ondemand/model` (Bearer); plantillas on-demand: `interior-study` y `exterior-study`
(nunca `music-box`). Cada request consume ~1-2 GB de RAM (OCP/VTK), así que conviene dimensionar el
servicio con al menos esa memoria por petición concurrente.

Variables del servicio en Railway:

```env
# Dockerfile dedicado del servicio on-demand (relativa al Root Directory `tools`):
RAILWAY_DOCKERFILE_PATH=catalog-builder/Dockerfile.ondemand
ONDEMAND_API_KEY=<token Bearer que inventa el equipo>
# Mismas S3_* que el catálogo (caché on-demand bajo catalog/ondemand/<grupo>/<clave>.glb):
S3_ENDPOINT=...
S3_BUCKET=...
S3_ACCESS_KEY_ID=...
S3_SECRET_ACCESS_KEY=...
S3_REGION=...
# Opcionales:
ONDEMAND_TOLERANCE=0.1
ONDEMAND_TEMPLATE_ALLOWLIST=interior-study,exterior-study
```

El backend lo consume por la red interna de Railway con estas variables (además de `CATALOG_ENABLED=true`
y las mismas `S3_*`):

```env
CAD_ONDEMAND_ENABLED=true
CAD_ONDEMAND_URL=http://<servicio>.railway.internal:<puerto>
CAD_ONDEMAND_API_KEY=<el mismo valor que ONDEMAND_API_KEY>
```

## Pruebas y calidad

```sh
uv run ruff check . && uv run ruff format --check . && uv run mypy
CATALOG_IDTF_CONVERTER=native/install/bin/IDTFConverter uv run pytest
```

Sin `IDTFConverter` los tests que generan U3D se omiten (en la imagen Docker siempre existe). Los tests no usan red: S3 se simula con
`moto` (en proceso y como servidor HTTP para probar el CLI como subproceso) y las fuentes STEP se generan en el propio test.
`scripts/measure_peak.py` mide tiempo y RSS máximo del árbol de procesos de cualquier comando.

## Docker y CI

```sh
# el contexto es tools/ porque la imagen incluye tools/model-generators/exterior e interior
docker build -f tools/catalog-builder/Dockerfile -t catalog-builder tools                      # imagen de producción
docker build -f tools/catalog-builder/Dockerfile --target test -t catalog-builder:test tools   # con herramientas de desarrollo y pruebas
docker run --rm catalog-builder:test                                       # ejecuta pytest
docker run --rm -e CATALOG_GIT_SHA=$(git rev-parse --short=7 HEAD) --user "$(id -u):$(id -g)" \
    -v "$PWD/out:/out" catalog-builder build --group demo --out /out
```

La imagen parte de `ubuntu:24.04` fijada por digest, compila `IDTFConverter` (u3d 1.5.2) en una etapa aparte, instala la locale
`en_US.UTF-8` (sin ella el conversor termina con `Exit code = 80000000`) y Mesa EGL/OSMesa para el póster, y usa `uv sync --frozen`.
Los paquetes `apt` no están fijados.

- `.github/workflows/catalog-ci.yml`: en cada PR que toque `tools/catalog-builder/` `tools/model-generators/exterior/` o `tools/model-generators/interior/`, construye con caché de capas (`type=gha`) la imagen de pruebas, ejecuta ruff, mypy y
  pytest (incluye `demo`, tres combinaciones reales del exterior y tres del interior de punta a punta, y la subida a un S3 simulado), construye la imagen de producción y genera y verifica `demo`.
- `.github/workflows/catalog.yml`: `workflow_dispatch` (entradas `groups` y `version`). Construye la imagen, descarga las fuentes con
  `--sources s3://`, genera, verifica y sube con los secretos `S3_*`. Las entradas pasan por variables de entorno y se validan con una expresión
  regular antes de usarse. Las acciones están fijadas por SHA de commit (con el tag en un comentario), el token es de solo lectura y los
  secretos `S3_*` se declaran únicamente en los pasos que los usan (validar, generar y subir). Solo puede ejecutarse en GitHub con los secretos configurados (tarea T7).

## Límites medidos

Medidas en un portátil de 8 núcleos con carga ajena alta (load average ≈ 8) y tolerancia 0,1 mm, con los 15 STEP reales:

| Medida | Valor |
| --- | --- |
| Lote de 15 cajas, un proceso, `--jobs 1` | 80 s dentro del proceso, 90,7 s de pared (2 a 9 s por caja; Llamas 7,8 a 9,4 s). El spike tardaba ≈128 s con un proceso por archivo. |
| RAM pico del árbol de procesos | 893 MB (importar OCP, VTK y pikepdf ya ocupa ≈600 MB). Con `--jobs N`, ≈0,9 GB por proceso de trabajo. |
| PDF | 99 KB (Rombos Grande) a 273 KB (Llamas Pequeña); límite del contrato 3,5 MB. |
| GLB | 152 KB (Rombos Mediana) a 949 KB (Llamas Grande, 39.428 triángulos); mesa hexagonal de 6 (22.012 triángulos, 44 piezas): 0,68 MB. Objetivo del contrato < 3 MB. |
| Póster | 45 a 62 KB. |
| Subida de las 15 cajas (45 archivos + manifiesto + puntero, 11,3 MB) a un S3 simulado local | 6 s. Contra Railway dependerá de la red. |

**Catálogo completo** (`build --group all`, 15 cajas + 36 del exterior, `--jobs 1`, tolerancia 0,1 mm, mismo portátil):

| Medida | Valor |
| --- | --- |
| Tiempo | 144,7 s dentro del proceso, 150,7 s de pared. Exterior: 80 s en total (máximo 3,9 s por combinación); cajas: 64 s. |
| RAM pico del árbol de procesos | 823 MB |
| PDF | 91 KB (`rectangular-6-ninguna-acero`) a 280 KB (`llamas-pequeno`); los 51 pasan `verify` y pesan menos de 3.500.000 bytes. |
| GLB | exterior de 277 KB (`rectangular-4-ninguna-acero`) a 1,03 MB (`hexagonal-8-cerrada-madera`, 30.776 triángulos); cajas de 156 KB a 972 KB. |
| Subida (153 archivos + manifiesto + puntero) a un S3 simulado | correcta; una segunda subida de la misma versión aborta sin escribir. |

`--jobs 2` funciona (15 cajas correctas, pico del árbol 2.217 MB), pero la medición de tiempo (95,8 s dentro del proceso) coincidió con una
compilación Docker en la misma máquina y no permite concluir que acelere. El valor por defecto es `--jobs 1`, que cabe en cualquier runner.
