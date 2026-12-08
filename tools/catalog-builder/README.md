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
uv run catalog-builder build --group cajas_musicales --out out \
    --sources /ruta/planos/cajas_musicales                    # genera out/catalog/<versión>/...
uv run catalog-builder verify --out out                       # comprobación sin red
S3_ENDPOINT=... S3_BUCKET=... S3_ACCESS_KEY_ID=... S3_SECRET_ACCESS_KEY=... S3_REGION=... \
    uv run catalog-builder upload --out out
```

### Comandos

| Comando | Qué hace |
| --- | --- |
| `build --group <g[,g]\|all> --out <dir> [--tolerance 0.1] [--jobs N] [--sources <ruta\|s3://>] [--version V]` | Genera PDF, GLB, póster y manifiesto. `all` son los grupos de producción (no incluye `demo`). Si falla **cualquier** combinación termina con código 1 y no escribe manifiesto ni `current.json`. |
| `verify --out <dir>` | Lee `current.json` y el manifiesto, valida el esquema, comprueba tamaños y sha256, verifica cada PDF (anotación 3D, U3D, vistas, póster, piezas y caras iguales al manifiesto) y cada GLB (nombres de nodo, colores, normales, triángulos, máximo 2 niveles). |
| `upload --out <dir> [--retries 4]` | Sube PDF, GLB y póster de cada modelo, luego `manifest.json` y **al final** `catalog/current.json`. |
| `list [--group ...]` | Muestra las combinaciones (clave y parámetros) de cada grupo. |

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
(`S3_BUCKET`) a un directorio temporal; no admite otro bucket ni prefijo.

### Versión y subida

La versión es `YYYYMMDDTHHMMSSZ-<sha7>` (hora UTC del build y commit). Con `--version` se fija explícitamente (de ella salen
`generated_at` y `generator.git_sha`). La subida lee cada objeto de vuelta y compara tamaño y sha256 antes de seguir; reintenta
errores transitorios con espera exponencial (1, 2, 4, 8 s, tope `--retries`) y no reintenta errores fatales (credenciales, bucket inexistente).
Si algo falla, `current.json` no se toca. Las versiones son inmutables y no se borran: la limpieza es manual.

**Un manifiesto parcial reemplaza al anterior.** `build --group cajas_musicales` genera un manifiesto que solo contiene las cajas; si se
publica, el backend perdería los demás grupos. Para publicar siempre se debe construir `all` (o la lista completa de grupos).

## Formatos generados

- **PDF 3D**: U3D (ECMA-363) con IDTFConverter, anotación `/3D` con pikepdf (ISO 32000-1 §13.6), vistas Isometrica, Frontal, Superior y
  Lateral, árbol de modelo abierto, página 2 con la imagen estática. Tolerancia por defecto 0,1 mm, sin decimación. Verificado en Acrobat
  Reader durante el spike (`spikes/pdf3d/INFORME.md`, sección 8.1).
- **GLB** (`catalog_builder/glb.py`): ver la justificación en el docstring del módulo. Resumen: `pygltflib` escribe las mismas mallas del PDF
  (no se vuelve a teselar), un nodo por pieza con el nombre exacto, un material PBR por pieza (`baseColorFactor` = color, metallic 0,
  roughness 0,7), normales por vértice, índices de 16 bits cuando caben, y como máximo dos niveles (grupo > pieza; el STEP con más niveles se
  aplana al primer nivel). Las unidades siguen en **milímetros** (`asset.extras.units`) y el eje vertical se rota de Z (CAD) a Y (glTF), por
  lo que el visor debe escalar. **Sin compresión** Draco ni meshopt: cualquier visor lo abre sin decodificadores y el tamaño ya cumple.
- **Póster**: JPEG 1600×1100 (la misma imagen va dentro del PDF).

## Cómo añadir un grupo

1. Crear `src/catalog_builder/groups/<grupo>.py` con una clase que cumpla el protocolo `ModelGroup` de `groups/base.py`:

   ```python
   class MiGrupo:
       group = "mi_grupo"            # carpeta en el bucket: [a-z][a-z0-9_]*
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
   Los colores se toman del `color` de la pieza (o de su ensamblaje padre). Unidades: milímetros.
4. Escribir un test con geometría diminuta generada en el propio test (ver `tests/test_groups.py`); sin STEP ni red.

El grupo `demo` (`groups/demo.py`: una caja o un cilindro con una perilla, 2 combinaciones) sirve de plantilla y se usa en CI.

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
docker build -t catalog-builder tools/catalog-builder                      # imagen de producción
docker build --target test -t catalog-builder:test tools/catalog-builder   # con herramientas de desarrollo y pruebas
docker run --rm catalog-builder:test                                       # ejecuta pytest
docker run --rm -e CATALOG_GIT_SHA=$(git rev-parse --short=7 HEAD) --user "$(id -u):$(id -g)" \
    -v "$PWD/out:/out" catalog-builder build --group demo --out /out
```

La imagen parte de `ubuntu:24.04` fijada por digest, compila `IDTFConverter` (u3d 1.5.2) en una etapa aparte, instala la locale
`en_US.UTF-8` (sin ella el conversor termina con `Exit code = 80000000`) y Mesa EGL/OSMesa para el póster, y usa `uv sync --frozen`.
Los paquetes `apt` no están fijados.

- `.github/workflows/catalog-ci.yml`: en cada PR que toque `tools/catalog-builder/`, construye la imagen de pruebas, ejecuta ruff, mypy y
  pytest (incluye el grupo `demo` de punta a punta con subida a un S3 simulado), construye la imagen de producción y genera y verifica `demo`.
- `.github/workflows/catalog.yml`: `workflow_dispatch` (entradas `groups` y `version`). Construye la imagen, descarga las fuentes con
  `--sources s3://`, genera, verifica y sube con los secretos `S3_*`. Las entradas pasan por variables de entorno y se validan con una expresión
  regular antes de usarse. Solo puede ejecutarse en GitHub con los secretos configurados (tarea T7).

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

`--jobs 2` funciona (15 cajas correctas, pico del árbol 2.217 MB), pero la medición de tiempo (95,8 s dentro del proceso) coincidió con una
compilación Docker en la misma máquina y no permite concluir que acelere. El valor por defecto es `--jobs 1`, que cabe en cualquier runner.
