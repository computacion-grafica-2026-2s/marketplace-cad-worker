# exterior-models

Generador paramétrico del grupo `muebles_exterior` (plantilla `exterior-study`): port a Python (build123d) de la
geometría que construye el macro de Inventor `MacroMuebleYPlanos.txt`. Solo el modelo 3D; no se portan los planos
2D (`GenerarPlano*`, vistas, notas) ni la interfaz (`InputBox`, `MsgBox`) ni el guardado de `.ipt/.iam`.

```python
from exterior_models import GROUP, TEMPLATE_ID, PARAMETERS, combinations, key, build

params = {"forma": "rectangular", "capacidad": "6", "sombrilla": "abierta", "acabado": "madera"}
key(params)  # "rectangular-6-abierta-madera"
root, labels = build(params)  # (build123d.Compound, {nombre: etiqueta en español})
```

Importar el paquete no construye nada. Dependencia de ejecución: solo `build123d`.

## Medidas paramétricas (largo y ancho)

Además de las opciones ENUM (`forma`, `capacidad`, `sombrilla`, `acabado`), la mesa rectangular acepta
dos medidas numéricas **opcionales** en centímetros (`NUMERIC_PARAMETERS`):

| Parámetro | Rango | Paso | Qué controla |
|---|---|---|---|
| `largo` | 120–300 cm | 10 | Largo del tablero (eje X) |
| `ancho` | 90–200 cm | 10 | Ancho del tablero (eje Y) |

Cuando se omiten, el largo se deriva de `capacidad` (120/180/240) y el ancho es el de siempre (90 cm),
así que las 36 combinaciones pre-generadas no cambian. Cuando se dan, el tablero, las bancas, los
tornillos del tablero y el plato de la base escalan a esa medida. La mesa hexagonal ignora `largo`/`ancho`
(su tamaño sale de `capacidad`).

```python
params = {
    "forma": "rectangular",
    "capacidad": "6",
    "sombrilla": "abierta",
    "acabado": "madera",
    "largo": "260",
    "ancho": "150",
}
key(params)  # "rectangular-6-abierta-madera-l260-a150"
root, _ = build(params)
```

Generar un modelo a una medida y exportarlo a STEP (geometría CAD real):

```
uv run python scripts/generate.py --largo 260 --ancho 150            # out/exterior-...step
uv run python scripts/generate.py --largo 300 --ancho 200 --png      # + vista isométrica (grupo preview)
```

## Uso

```
uv sync --group preview
uv run pytest                      # ~35 s: construye, mide y tesela las 36 combinaciones
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run python scripts/preview.py   # hoja de contactos en out/contact_sheet.png (ignorado por git)
uv run python scripts/preview.py --key hexagonal-6-abierta-madera --size 1000 --view side   # o --view top
```

## Convenciones

- **Unidades:** milímetros (el macro usa cm; el código conserva las cifras del VBA en cm y `prims.py` multiplica por 10).
- **Ejes:** +Z es vertical y el origen está en el piso, en el centro de la base de la mesa. El macro construye con +Z
  vertical y al final gira todo para que +Y quede arriba (`OrientarEnsamblajeVerticalY`); ese giro **no** se porta.
  En la mesa rectangular el lado largo va en X; las bancas quedan en y = ±700 mm.
- **Jerarquía:** raíz → hijos (piezas sueltas y subensamblajes `Taburete_n`, `Banca_n`, `Sombrilla`) → hojas.
  Máximo 2 niveles bajo la raíz. Todos los nombres son únicos en el árbol y cumplen `[A-Za-z0-9_-]`.
- **Etiquetas:** `build` devuelve `nombre -> etiqueta` para todos los nodos (incluidos subensamblajes).
- **Colores:** cada hoja lleva `color` RGB (float 0-1). Tabla:

| Apariencia de Inventor | RGB estimado | Uso |
|---|---|---|
| `Black` | (0,10; 0,10; 0,11) | base de mesa, base de silla/banca, piezas metálicas de la sombrilla |
| `Steel - Satin` | (0,66; 0,68; 0,70) | tornillos; tablero y asientos si `acabado=acero` |
| `Oak` | (0,72; 0,53; 0,32) | tablero y asientos si `acabado=madera` |
| Tela (`Fabric - White`, primer candidato de `AplicarAparienciaTela`) | (0,93; 0,93; 0,89) | paneles de la sombrilla |

Son estimaciones visuales: sin Inventor no se pudieron leer los valores reales de la biblioteca.

## Correspondencia macro → código

| Macro (VBA) | Código |
|---|---|
| Parámetros de entrada, 2×3×3×2 | `catalog.py`: `PARAMETERS`, `combinations`, `key` |
| Radio hexágono 75/95/115, largo 120/180/240, patrones de tornillos (`MesaX/Y`, `SillaX/Y`), `DistSilla`, `OffsetY` | `macro.py`: `layout`, `seat_positions` |
| PIEZA 1 `Base_Mesa` | `furniture.table_base` |
| PIEZA 2 `Tablero_Mesa` (agujero de sombrilla r 2,5; agujeros ciegos 2,2) | `furniture.table_top` |
| PIEZA 3 `Tornillo_M10` | `furniture.screw` |
| PIEZAS 4 y 5 `Base_Silla`, `Asiento_Silla` (taburete o banca) | `furniture.seat_base`, `furniture.seat_top` |
| PIEZAS 6 a 10 de la sombrilla (`CrearParteMastil/Corredera/Varilla/Tensor/Panel`) | `umbrella.mast/slider/rib/stretcher/panel` |
| `DibujarHexagono`, `DibujarRectOrientado` | `prims.hexagon_points`, `umbrella._oriented_tab` |
| `DimensionesPanel`, `sCorr` | `umbrella.panel_size`, `umbrella.slider_offset` |
| `InstanciarSombrilla`, `MatrizXZ`, `MatrizXY` | `umbrella.build_umbrella` (marcos con `Plane(origin, x_dir, z_dir)`) |
| `AplicarApariencia*` | `colors.py` |
| `ConstruirEnsamblaje` | `assembly.build` |
| `GenerarPlano*`, `InsertarVista*`, `InputBox`, `CrearCarpetaProyecto`, `SaveAs` | no portado |

Piezas por combinación (calculado del VBA y comprobado en `tests/test_models.py`): hexagonal = 2 + 6 tornillos de mesa
+ capacidad × (2 + 4); rectangular = 2 + 4 tornillos (6 si capacidad 8) + 2 × (2 + 8); sombrilla añade 26 piezas
(mástil, corredera, 8 varillas, 8 tensores, 8 paneles).

## Desviaciones y decisiones

- La sombrilla de las dos variantes se construye en un solo ensamblaje (el macro además genera el otro estado para
  el plano; aquí no).
- Los sólidos se solapan igual que en el macro (por ejemplo el mástil atraviesa la columna de la base): son piezas
  separadas, no se fusionan.
- `acabado=acero` usa `Steel - Satin` también para tablero y asientos, igual que el macro; por eso tornillos y
  tablero tienen el mismo gris.
- Las extrusiones simétricas de Inventor (`kSymmetricExtentDirection`) se interpretaron como distancia **total**
  repartida a ambos lados (corredera 8 cm, pestañas 6 cm, panel 0,3 cm).
- Nombres únicos en todo el árbol: las piezas de cada taburete/banca llevan el número (`Base_Taburete_1`,
  `Tornillo_M10_T1_01`, `Tornillo_M10_B2_08`); los tornillos de la mesa son `Tornillo_M10_01..`.
- Las capturas `Ensamblaje mesa hexagonal/cuadrada.png` muestran la sombrilla como un disco liso y una mesa cuadrada
  (no rectangular de 6 personas). No coinciden con el código del macro (paneles de 8 varillas, largo 120/180/240 cm),
  así que se siguió el código VBA y la captura `Plano generado automaticamente.png`.

## Preguntas abiertas

- ¿Los colores reales de la biblioteca de Inventor (`Oak`, `Steel - Satin`, `Black`) se pueden exportar? Hoy son estimaciones.
- La sombrilla "cerrada" a 2° no es exactamente cilíndrica (los paneles trapezoidales quedan casi verticales): es
  lo que da el macro. ¿Se acepta, o se prefiere un modelo cerrado más compacto?
- ¿Se quiere compartir mallas entre instancias (30 tornillos) en el GLB/U3D? Aquí cada instancia es un sólido aparte.
