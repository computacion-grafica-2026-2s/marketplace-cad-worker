# interior-models

Generador paramétrico del grupo `muebles_interior` (plantilla `interior-study`): **escritorio de estudio con silla**,
modelado por código con build123d. No existía un modelo de origen (ni macro ni CAD): el diseño es propio.

```python
from interior_models import (
    GROUP,
    TEMPLATE_ID,
    PARAMETERS,
    NUMERIC_PARAMETERS,
    PARAMETER_LABELS,
    OPTION_LABELS,
    combinations,
    key,
    build,
)

params = {"cajon": "con", "acabado": "roble", "largo": "180", "ancho": "70"}
key(params)  # "con-roble-l180-a70"
root, labels = build(params)  # (build123d.Compound, {nombre: etiqueta en español})
```

Importar el paquete no construye nada. Dependencia de ejecución: solo `build123d`.

## Por qué este producto y estos parámetros

- Un escritorio con su silla es un mueble de interior reconocible, con medidas ergonómicas estándar y piezas
  suficientes para que el modelo 3D sea creíble (tablero, patas, largueros, tornillos, cajón, silla).
- `largo` (ancho del escritorio, eje X) y `ancho`/fondo (profundidad, eje Y) son parámetros **NUMBER** en
  centímetros, con **paso 1 cm**, para que el usuario pida la medida exacta que quiera. `cajon` (sin/con) añade o
  quita un subensamblaje completo. `acabado` (roble/nogal/blanco) cambia los colores sin cambiar la forma.
- Las medidas libres no se enumeran. El catálogo pre-generado se queda sobre el dominio ENUM (`cajon` × `acabado` =
  **6 combinaciones**, tamaño por defecto); las medidas numéricas son para la generación on-demand.

## Parámetros

| Parámetro | Etiqueta | Tipo | Dominio |
|---|---|---|---|
| `largo` | Ancho del escritorio | NUMBER (cm) | 80–200, paso 1; por defecto 160 |
| `ancho` | Fondo del escritorio | NUMBER (cm) | 40–100, paso 1; por defecto 60 |
| `cajon` | Cajón | ENUM | `sin` → Sin cajón, `con` → Con cajón |
| `acabado` | Acabado | ENUM | `roble` → Roble, `nogal` → Nogal, `blanco` → Blanco |

La clave ENUM es `<cajon>-<acabado>` (ej. `con-roble`); `combinations()` varía primero `cajon`. Cuando se dan medidas
numéricas se añaden a la clave como sufijo, p. ej. `con-roble-l180-a70`; los decimales usan `p` en vez de `.` para
mantener `[a-z0-9-]` (p. ej. `l175p5`). `largo` y `ancho` son opcionales: ausentes, se usa el tamaño por defecto.
`build`, `key` y `validate` lanzan `ValueError` si faltan/sobran claves ENUM, un valor ENUM no es cadena o está fuera de
dominio, o un valor numérico cae fuera de su rango o del paso.

## Dimensiones (mm)

| Elemento | Medida |
|---|---|
| Tablero | largo × fondo × 25; cara superior a **740** mm; esquinas redondeadas r 15 |
| Patas | 4 de 50 × 50 × 715, a 20 mm del borde del tablero |
| Largueros | 2 laterales y 1 trasero, 25 × 80, bajo el tablero |
| Cajonera (con cajón) | 300 mm de ancho bajo el tablero, junto a la pata derecha; frente de 18 mm con tirador; caja interior de contrachapado |
| Silla | asiento a **450** mm, altura total 850, ancho 380; patas de acero 30 × 30; respaldo tapizado |
| Holgura | la silla entra bajo el tablero (rodillas libres: 715 − 450 = 265 mm) |
| Tornillería | 4 tornillos M6 de cabeza cilíndrica (cabeza r 6 × 4, vástago r 3 × 60) a través de las patas hacia los largueros laterales |

Las coordenadas Y (patas, larguero trasero, cajón y silla) están escritas para el fondo de referencia de 600 mm y se
escalan proporcionalmente al fondo pedido (`DeskDims.sy`), de modo que la pieza queda proporcionada a cualquier
profundidad; la silla se desplaza hacia fuera con un escritorio más profundo.

## Convenciones

- **Unidades:** milímetros. **Ejes:** +Z arriba; origen en el piso, en el centro de la huella del escritorio;
  X a lo largo del ancho (`largo`); el usuario se sienta en −Y; el fondo del escritorio está en +Y; cajón a la derecha (+X).
- **Jerarquía:** raíz → `Escritorio`, `Cajon` (solo si `cajon=con`), `Silla` → piezas. Máximo 2 niveles bajo la raíz.
  Nombres únicos, solo `[A-Za-z0-9_-]` (p. ej. `Tablero_Escritorio`, `Pata_Silla_3`, `Tornillo_M6_2`).
- **Etiquetas:** `build` devuelve `nombre -> etiqueta en español` para todos los nodos, incluidos los subensamblajes.
- **Colores** (RGB 0-1, estimaciones visuales):

| Uso | RGB |
|---|---|
| Roble (tablero, patas, largueros, cajonera y frente) | (0,72; 0,53; 0,32) |
| Nogal (ídem) | (0,36; 0,23; 0,14) |
| Blanco (ídem) | (0,93; 0,93; 0,91) |
| Acero (tornillos, tirador) | (0,66; 0,68; 0,70) |
| Metal negro (patas y postes de la silla) | (0,12; 0,12; 0,13) |
| Tela azul grisácea (asiento y respaldo) | (0,25; 0,32; 0,42) |
| Contrachapado (caja del cajón) | (0,80; 0,68; 0,50) |

## Uso

```
uv sync --group preview
uv run pytest -s                    # construye, mide y tesela las 6 combinaciones ENUM
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run python scripts/generate.py --largo 180 --ancho 70        # STEP a medida en out/
uv run python scripts/generate.py --largo 180 --ancho 70 --png  # + PNG isométrico (grupo preview)
uv run python scripts/preview.py    # hoja de contactos en out/contact_sheet.png (ignorado por git)
uv run python scripts/preview.py --key con-nogal --size 900 --view side   # o --view top
```

## Limitaciones

- El cajón está cerrado: la caja interior queda dentro de la cajonera y no se modela el movimiento ni las correderas.
- Los sólidos se solapan donde un tornillo entra en la pata o el larguero; son piezas separadas, no se fusionan.
- La cajonera siempre va a la derecha y mide 300 mm; la silla no cambia con el ancho (`largo`), solo con el fondo.
- Los colores son estimaciones, sin textura de veta.
- No hay planos 2D ni lista de materiales en este generador.
