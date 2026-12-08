# Informe del spike: PDF 3D sin Inventor, en Linux

Fecha: diciembre de 2026. Rama `spike/pdf3d`. Código en `spikes/pdf3d/` (ver [README.md](README.md)).

## 1. Objetivo y respuesta corta

Se buscaba una forma de producir, en Linux, sin Inventor ni Windows y sin servicios en la nube, un PDF
con un modelo 3D que el cliente pueda girar en Adobe Acrobat Reader de escritorio, a partir de los STEP
de las cajas musicales o de geometría generada por código.

Se construyeron y midieron dos caminos completos que comparten todo salvo el formato 3D:

- **Camino A (U3D):** STEP o build123d → malla por pieza (OCP) → IDTF → `IDTFConverter` → U3D → PDF (pikepdf).
- **Camino B (PRC):** el mismo frente → `mesh2prc` (escritor PRC de Asymptote) → PRC → PDF (pikepdf).

Los dos generan PDF válidos para las 15 cajas y la mesa procedural, todos por debajo de 3,5 MB con
mucho margen: Llamas Grande, el caso más pesado, ocupa 271 KB (U3D) o 574 KB (PRC) con tolerancia de
0,1 mm, y como máximo 833 KB / 1,6 MB con la tolerancia más fina probada (0,01 mm). Todo es software
libre con licencias permisivas o LGPL. **Durante el spike no se pudo abrir Acrobat**: la estructura del PDF
se verificó con herramientas independientes. Después, una persona del equipo abrió los PDF en Acrobat Reader
y confirmó que el 3D funciona (sección 8.1); la decisión final entre U3D y PRC está en la sección 11.2.

## 2. Entorno de prueba

| Elemento | Valor |
| --- | --- |
| Máquina | portátil, Arch Linux, kernel 7.3, 8 núcleos, 17 GB de RAM, GPU no usada |
| Python | 3.13 gestionado con `uv` 0.13.9 (`spikes/pdf3d/uv.lock`) |
| Compilador | GCC del sistema, CMake ≥ 3.27 |
| Reproducción limpia | imagen Docker Ubuntu 24.04 sin GPU ni X (`spikes/pdf3d/Dockerfile`), ver sección 7.3 |
| Entradas | 15 STEP de `planos/cajas_musicales` (2 a 14 MB, AP214, OCC 7.9) y la mesa procedural `table:6` |

Los STEP no se copiaron al repositorio; los scripts los leen desde la ruta que se les pase.

## 3. Inventario de opciones

Fechas de último release tomadas de PyPI y GitHub el 7 de diciembre de 2026. "Sin interfaz" significa
que corre en un proceso por lotes sin pantalla. Columna "Estado": **usado** (en la prueba de concepto),
**probado** (ejecutado pero no elegido), **no probado** (solo documentado) o **descartado** (con motivo).

### 3.1 Leer STEP y teselar

| Opción | Licencia | Último release | Linux sin interfaz | Estado y notas |
| --- | --- | --- | --- | --- |
| [OCP](https://github.com/CadQuery/OCP) (`cadquery-ocp` 8.0.1.1, OCCT 8.0) | Apache-2.0 (bindings); OCCT LGPL-2.1 con excepción | 2026-10-05 | sí, wheel de pip | **Usado.** `STEPCAFControl_Reader` (XCAF) trae nombres, colores y ensamblaje; `BRepMesh_IncrementalMesh` tesela con flecha lineal y angular. |
| [build123d](https://github.com/gumyr/build123d) 0.14.0 | Apache-2.0 | 2026-12-04 | sí | **Usado.** `import_step` ya resuelve XCAF a un árbol con `label` y `color`; también construye la mesa procedural. |
| CadQuery 2.8.0 | Apache-2.0 | 2026-06-21 | sí | No probado. Mismo núcleo OCP; equivalente a build123d para este uso. |
| FreeCAD 26.3 (`FreeCADCmd`) | LGPL-2.1 | 2026-12-03 | sí, pero pesado | No probado. Aporta poco sobre OCP y añade una instalación grande. |
| trimesh 5.2.2 + cascadio 0.1.1 | MIT | 2026-11-22 / 2026-07-28 | sí | No probado. Convierte STEP a GLB con OCCT; no escribe U3D ni PRC, así que solo serviría como lector. |
| gmsh 4.15.2 | GPL-2.0+ | 2026-03-24 | sí | Descartado: mallador de elementos finitos, GPL, sin ventaja aquí. |
| pythonocc-core | LGPL-3.0 | solo conda | sí | No probado: sin wheel en PyPI, complica `uv`. |

### 3.2 Simplificar la malla (decimación) conservando piezas y colores

La decimación se hace **por pieza**, así que nombres y colores se conservan siempre. La palanca
principal resultó ser la tolerancia del teselado, no la decimación (sección 6).

| Opción | Licencia | Último release | Linux sin interfaz | Estado y notas |
| --- | --- | --- | --- | --- |
| Tolerancia de `BRepMesh` (OCP) | ver arriba | ver arriba | sí | **Usado** como palanca principal de tamaño. |
| [fast-simplification](https://github.com/pyvista/fast-simplification) 0.2.0 | MIT | 2026-08-12 | sí | **Usado** (opción `--reduce`). Quadric edge collapse; no bloquea aristas vivas, de ahí los artefactos medidos. |
| PyMeshLab 2025.7.post1 | GPL-3.0 | 2026-01-30 | sí | No probado. Filtros de mejor calidad (preservar bordes y normales), pero GPL al importarlo desde nuestro código. |
| Open3D 0.20.0 | MIT | 2026-09-16 | sí | No probado. `simplify_quadric_decimation`. |
| pyfqmr 0.5.0 | MIT | 2025-08-23 | sí | No probado. |
| VTK `vtkQuadricDecimation` (9.6/9.7) | BSD-3-Clause | 2026-11-03 | sí | No probado; VTK ya es dependencia (render del póster). |

### 3.3 Escribir U3D o PRC

| Opción | Formato | Licencia | Último release | Linux sin interfaz | Estado y notas |
| --- | --- | --- | --- | --- | --- |
| [u3d de alemuntoni](https://github.com/alemuntoni/u3d) 1.5.2 → `IDTFConverter` | U3D | Apache-2.0 | 2025-09-09 | sí (se compila) | **Usado** (camino A). Fork que mantiene el autor de MeshLab. Acepta grupos, varias piezas, materiales y normales en IDTF de texto. |
| SDK U3D original de Intel ([ningfei/u3d](https://github.com/ningfei/u3d)) | U3D | Apache-2.0 | último commit 2016 | no compila | **Probado y descartado**: falla con GCC actual (C++17 prohíbe las especificaciones dinámicas de excepciones). |
| MeshLab 2025.07 / PyMeshLab (exportar `.u3d`) | U3D | GPL-3.0 | 2025-07-22 | sí | No probado. Usa el mismo `IDTFConverter` por debajo y trabaja malla por malla; generar el IDTF nosotros da control directo sobre grupos, nombres y materiales. |
| [Asymptote `prc/`](https://github.com/vectorgraphics/asymptote/tree/master/prc) → `mesh2prc` (nuestro) | PRC | LGPL-3.0-or-later | repositorio activo (commit fijado del 2026-12-04; `prc/` cambió por última vez el 2025-02-09) | sí (se compila) | **Usado** (camino B). Escribe árbol de productos, materiales y teselado sin la compresión "alta" de PRC, por eso pesa el doble que U3D. |
| Asymptote (lenguaje) 3.16 | PRC | GPL-3.0 | activo | sí, con TeX Live | No probado: exige TeX Live y escribir la escena en su lenguaje. |
| [nanoPRC](https://github.com/CascadiaVoxel/nanoPRC) | PRC | AGPL-3.0 (licencia comercial aparte) | sin releases, activo | sí | **Descartado por licencia.** Escribe PRC con teselado comprimido y un PDF mínimo, pero es AGPL y además marca cada archivo con una huella de procedencia. |
| libPRC (XenonofArcticus) | PRC | sin licencia clara | último commit 2015 | ? | Descartado: abandonado y con licencia dudosa. |
| HOOPS Publish + Exchange (Tech Soft 3D) | PRC con B-rep exacto, U3D | comercial | activo | sí ([soporte Linux desde 2018](https://www.engineering.com/3d-data-publishing-toolkit-updated-for-2018/)) | Solo comparación. Prueba gratuita bajo solicitud; precio por cotización. Es la opción de calidad máxima (B-rep, PMI). |
| Aspose.3D para Python vía .NET 26.11 | U3D (PDF) | comercial | 2026-11-27 | sí (.NET) | Solo comparación. US$799 por desarrollador, licencia temporal de 30 días ([precios](https://purchase.aspose.com/pricing/3d/python-net)). Su documentación indica que no soporta PRC ([formatos](https://docs.aspose.com/3d/python-net/supported-file-formats/)). Requiere Python < 3.14. |
| Tetra4D Converter | PRC | comercial | activo | **no** (plugin de Acrobat Pro en Windows/macOS) | Solo comparación. Precio de distribuidor de referencia: ¥100.000 en Japón ([univcoop](https://software.univcoop.or.jp/item/14476)). |
| PDF3D SDK / ReportGen (Visual Technology Services, hoy Apryse) | U3D/PRC | comercial | **fin de soporte 31-12-2023** | sí | Descartado: [Apryse terminó el soporte](https://apryse.com/brands/pdf3d-end-of-life-notice). |

### 3.4 Incrustar el modelo en el PDF

| Opción | Licencia | Último release | Linux sin interfaz | Estado y notas |
| --- | --- | --- | --- | --- |
| [pikepdf](https://github.com/pikepdf/pikepdf) 10.18.4 (qpdf) | MPL-2.0 | 2026-12-05 | sí | **Usado.** La anotación `/3D`, las vistas y la activación se escriben a mano según ISO 32000-1 §13.6, con la misma matemática de cámara que media9. Sin LaTeX. |
| LaTeX + media9 1.30 | LPPL-1.3c | 2025-06-24 | sí, con TeX Live | No probado (no hay TeX instalado). Muy usado y maduro, pero añade TeX Live a la imagen de CI y una plantilla. No crea U3D/PRC: necesita el mismo conversor. |
| libHaru 2.4.6 | zlib | 2026-03-26 | sí | No probado. API en C para anotaciones 3D con U3D (no PRC); sin binding Python mantenido. |
| pypdf 7.3 / ReportLab 5.1 | BSD | diciembre 2026 | sí | pypdf se usa para **verificar**; ninguno de los dos tiene API de 3D (habría que escribir objetos crudos, como hacemos con pikepdf). |
| Aspose.PDF para Python vía .NET 26.11 | comercial | 2026-12-01 | sí | Solo comparación. Tiene `PDF3DAnnotation` con contenido U3D/PRC ([referencia](https://reference.aspose.com/pdf/python-net/aspose.pdf.annotations/pdf3dannotation/)). US$1.199 por desarrollador ([precios](https://purchase.aspose.com/pricing/pdf/python-net)); licencia temporal de 30 días. |
| Apryse SDK | comercial | activo | sí | Solo comparación. No ofrece autoría 3D (su línea PDF3D está fuera de soporte); su API de bajo nivel permitiría lo mismo que pikepdf. Precio por cotización. |
| Acrobat SDK / Adobe PDF Library (Datalogics) | comercial | activo | Acrobat SDK no (exige Acrobat en Windows/macOS); APDFL sí | Solo comparación; precio por cotización. |

## 4. Caminos construidos

### 4.1 Frente común: de STEP o código a mallas por pieza

1. **Lectura.** `build123d.import_step` (XCAF de OCCT) devuelve el ensamblaje con nombre y color por pieza.
   Las 15 cajas traen las 4 piezas esperadas con su color (`Caja` 0,80/0,62/0,40, `Tapa_electronica`
   0,86/0,68/0,45, `Tapa_bisagra` 0,72/0,52/0,32, `Pasador` 0,60/0,60/0,65).
2. **Geometría procedural.** `sources.build_hex_table` construye en build123d la mesa hexagonal del macro
   (Forma=2, Capacidad=6, sin sombrilla) en mm: base y columna de la mesa, tablero con agujeros ciegos,
   6 tornillos M10, y 6 taburetes (base, asiento, 4 tornillos) agrupados como sub-ensamblaje
   `Taburete_n`. Total: 44 piezas en 2 niveles de jerarquía.
3. **Teselado.** `BRepMesh_IncrementalMesh` con flecha lineal `--tol` (mm) y angular `--ang` (0,5 rad).
4. **Soldado y normales.** Los vértices de caras B-rep vecinas se sueldan (1e-4 mm) y luego se vuelven a
   separar solo donde el ángulo diedro supera 30°. Así las aristas vivas quedan vivas y las superficies
   curvas suaves, con normales por vértice ponderadas por área.
5. **Decimación opcional** por pieza con fast-simplification (`--reduce`).

### 4.2 Camino A: U3D

`u3d.py` escribe IDTF de texto: un nodo `GROUP` raíz con el nombre del modelo, un `GROUP` por
sub-ensamblaje, un nodo `MODEL` por pieza con su malla, y un `SHADER` + `MATERIAL` + modificador de
sombreado por pieza con su color difuso. `IDTFConverter` lo convierte a U3D (ECMA-363).

### 4.3 Camino B: PRC

`prc.py` serializa las mallas en un binario simple y `native/mesh2prc.cc` (≈120 líneas) las pasa al
escritor PRC de Asymptote: un grupo raíz, un grupo por sub-ensamblaje y un grupo con nombre por pieza,
cada uno con su material. Con `--no-normals` no se guardan normales y el visor las calcula con el ángulo
de pliegue que va en el archivo; con `--quantum 0.001` las coordenadas se redondean a 1 µm para que zlib
comprima mejor.

### 4.4 PDF (común)

`pdf.py` escribe con pikepdf:

- Página 1, A4 apaisada: título, anotación `/3D` sobre casi toda la página y dos líneas de ayuda, incluida
  la instrucción para la barra amarilla de Acrobat (sección 9).
- Flujo `/3D` con `/Subtype /U3D` o `/PRC`, comprimido con Flate solo si ahorra más del 5 %.
- Cuatro vistas con nombre (`/VA`): Isometrica (inicial, `/DV 0`), Frontal, Superior y Lateral, con fondo
  blanco, iluminación `/CAD` y render sólido. La matriz cámara-mundo (`/C2W`) se calcula igual que media9.
- Activación al abrir la página (`/3DA /A /PO`), barra de herramientas y **árbol de modelo abierto**
  (`/NP true`) para poder ocultar piezas.
- Apariencia (`/AP /N`): la imagen estática del modelo. Es lo que muestran los visores sin 3D y lo que se
  imprime.
- Página 2 de respaldo: la misma imagen en grande con una nota para navegadores, móviles y Vista Previa.
- PDF 1.6 para U3D; PDF 1.7 con extensión Adobe nivel 3 para PRC.

La imagen estática se genera con VTK fuera de pantalla (EGL u OSMesa, sin X), con la misma cámara que la
vista inicial, y se guarda como JPEG de 1600×1100 (31 a 53 KB según el modelo).

![Página 1 de Mandala Pequeña vista con poppler (visor sin 3D)](docs/pagina1_mandala.jpg)

## 5. Método de medición

- `bench/plan.json` (generado por `scripts/make_plan.py`) define 95 corridas; `pdf3d bench` ejecuta cada
  una en un proceso nuevo y guarda `bench/results.jsonl`. Las tablas salen de `scripts/report_tables.py`.
- **Tiempo de pared:** desde lanzar el proceso hasta que termina. Incluye unos 4,5 s fijos de arranque e
  importación de OCP y VTK. "Teselado" incluye la lectura del STEP; "U3D/PRC" es la escritura del IDTF o
  binario más el conversor.
- **RAM pico:** máximo de la suma de RSS del proceso y sus hijos (Python + conversor), muestreado cada
  50 ms con psutil. Solo importar build123d, VTK y pikepdf ya ocupa 612 MB (VmHWM medido), así que el
  trabajo real añade entre 100 y 330 MB.
- **Triángulos:** total del modelo después de soldar y decimar.
- **Tamaño:** bytes del PDF final (incluye el póster JPEG) y del artefacto U3D/PRC sin comprimir.
- Las corridas se hicieron en serie, sin otra carga relevante. Después de medir se cambió el texto de
  ayuda de la página 1, lo que añade 144 bytes a cada PDF; las tablas no se repitieron por eso.

Formato PRC en todas las tablas salvo la D: `--no-normals --quantum 0.001`. U3D: normales incluidas,
`-pq 1000`.

## 6. Resultados

### 6.1 Casos obligatorios (tolerancia 0,1 mm)

| Caso | Formato | Triángulos | U3D/PRC (KB) | PDF (KB) | < 3,5 MB | Tiempo (s) | Teselado (s) | Conversor (s) | RAM pico (MB) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Mandala Pequeña | U3D | 16.044 | 116 | 172 | sí | 7,1 | 1,2 | 0,9 | 718 |
| Mandala Pequeña | PRC | 16.044 | 236 | 292 | sí | 6,2 | 1,1 | 0,04 | 723 |
| Llamas Grande | U3D | 39.428 | 237 | 271 | sí | 11,5 | 4,2 | 2,4 | 790 |
| Llamas Grande | PRC | 39.428 | 526 | 574 | sí | 9,6 | 4,7 | 0,09 | 790 |
| Mesa hexagonal 6 (procedural) | U3D | 22.012 | 181 | 180 | sí | 7,0 | 0,7 | 1,2 | 722 |
| Mesa hexagonal 6 (procedural) | PRC | 22.012 | 321 | 355 | sí | 6,7 | 0,6 | 0,04 | 725 |

El PDF U3D puede pesar menos que el U3D crudo porque el flujo se comprime con Flate.

### 6.2 Curva tolerancia de teselado contra tamaño

Llamas Grande (14 MB de STEP, 926 caras):

| Tolerancia (mm) | Triángulos | PDF U3D (KB) | PDF PRC (KB) | Tiempo U3D (s) | Tiempo PRC (s) | RAM pico (MB) |
| --- | --- | --- | --- | --- | --- | --- |
| 0,01 | 137.566 | 833 | 1.642 | 24,3 | 10,1 | 834 a 842 |
| 0,02 | 92.460 | 559 | 1.157 | 16,0 | 10,1 | 798 a 815 |
| 0,05 | 58.956 | 367 | 787 | 21,0 | 9,1 | 796 |
| 0,1 | 39.428 | 271 | 574 | 10,9 | 9,5 | 789 a 792 |
| 0,2 | 30.870 | 229 | 468 | 11,3 | 10,0 | 787 a 788 |
| 0,5 | 26.056 | 206 | 411 | 11,1 | 9,1 | 785 a 786 |
| 1,0 | 24.152 | 200 | 391 | 9,7 | 8,3 | 784 a 786 |

Mandala Pequeña: de 31.304 triángulos (0,01 mm; U3D 292 KB, PRC 525 KB) a 14.304 (1,0 mm; 158 / 264 KB).
Mesa procedural: de 64.340 triángulos (0,01 mm; 484 / 1.001 KB) a 14.028 (1,0 mm; 125 / 224 KB).
Las tablas completas están en [bench/tables.md](bench/tables.md).

La curva se aplana por debajo de unos 24.000 triángulos en Llamas: las caras planas con contornos
recortados muy complejos (el grabado) necesitan esos triángulos aunque la tolerancia sea grande. El
tiempo de U3D a 0,05 mm (21 s) es un valor atípico de esa corrida; el teselado tardó 10,2 s frente a
unos 4 s en las demás.

### 6.3 Decimación (Llamas Grande, tolerancia 0,05 mm)

| Reducción | Triángulos | PDF U3D (KB) | PDF PRC (KB) |
| --- | --- | --- | --- |
| 0 % | 58.956 | 367 | 787 |
| 50 % | 29.694 | 282 | 500 |
| 75 % | 15.104 | 189 | 306 |
| 90 % | 6.348 | 130 | 177 |

### 6.4 Ajustes de los codificadores (Llamas Grande, tolerancia 0,01 mm, 137.566 triángulos)

| Ajuste | Artefacto (KB) | PDF (KB) | Conversor (s) |
| --- | --- | --- | --- |
| PRC con normales, coordenadas en doble precisión | 3.879 | 3.927 (**no cabe**) | 0,51 |
| PRC sin normales | 2.142 | 2.190 | 0,24 |
| PRC sin normales, redondeo 1 µm (**recomendado**) | 1.593 | 1.642 | 0,25 |
| PRC sin normales, redondeo 10 µm | 1.442 | 1.491 | 0,31 |
| U3D con normales, `-pq 1000` (**recomendado**) | 846 | 833 | 11,1 |
| U3D sin normales (`-en 1`) | 816 | 798 | 3,3 |
| U3D con normales, `-pq 500` | 605 | 653 | 10,7 |

U3D cuantiza y comprime la malla internamente, por eso pesa la mitad que PRC con el escritor de Asymptote,
que guarda el teselado sin la compresión alta de PRC. Quitar normales en U3D ahorra solo un 4 %, y no
vale el riesgo de depender del cálculo del visor; en PRC ahorra un 44 %.

### 6.5 Lote completo (15 cajas + mesa, tolerancia 0,1 mm)

| Formato | Archivos | PDF mín. (KB) | PDF máx. (KB) | Todos < 3,5 MB | Tiempo total en serie (s) | RAM pico máx. (MB) |
| --- | --- | --- | --- | --- | --- | --- |
| U3D | 16 | 99 | 273 | sí | 128 | 877 |
| PRC | 16 | 120 | 574 | sí | 108 | 879 |

Los 16 archivos del lote tardan unos 2 minutos en serie en el portátil; de ese tiempo, unos 72 s
(16 × 4,5 s) son arranque de Python. Un proceso por lote en lugar de uno por archivo lo bajaría a menos de un minuto.

### 6.6 Llamas Grande: tamaño mínimo aceptable y detalle que se pierde

Se renderizó el mismo primer plano de la cara frontal (zoom 2,6×) con cada tolerancia
(`scripts/detail_montage.py`):

![Llamas Grande, primer plano por tolerancia](docs/llamas_tolerancia.jpg)

- **0,01 a 0,2 mm:** no se distinguen a este aumento. Las ranuras de las llamas y las medias lunas están
  completas y las curvas se ven continuas.
- **0,5 mm:** las curvas de las ranuras se ven como polilíneas (facetas visibles en la llama derecha). Las
  formas siguen completas.
- **1,0 mm:** además de las facetas, las ranuras más finas se cortan (la llama interior y la derecha
  muestran tramos que desaparecen).

Decimación sobre 0,2 mm y 0,05 mm:

![Llamas Grande, primer plano por decimación](docs/llamas_decimacion.jpg)

- **50 %:** las ranuras se conservan, pero el borde superior de la caja se deforma (cuña oscura arriba).
- **75 %:** se deforman las medias lunas y las puntas de las ranuras.
- **90 %:** las ranuras se rompen y aparecen manchas de sombreado.

**Conclusión:** el tamaño mínimo aceptable de Llamas Grande es el de **tolerancia 0,2 mm, sin decimación:
30.870 triángulos, 229 KB en U3D o 468 KB en PRC**. Por debajo solo se gana poco (200 KB a 1,0 mm) a
cambio de facetas y ranuras cortadas, y la decimación introduce errores de forma. Como todo cabe con
holgura, se recomienda producir con **0,05 a 0,1 mm** (U3D 271 a 367 KB) y no usar decimación para las
cajas. La decimación queda disponible para modelos futuros mucho más pesados (por ejemplo chasis de
drones con muchas piezas).

## 7. Verificación estructural sin Acrobat

### 7.1 Qué comprueba `pdf3d verify`

El lector es **pypdf**, distinto de la biblioteca que escribe (pikepdf). Para cada PDF comprueba:

| Comprobación | Cómo |
| --- | --- |
| Página 1 con una anotación `/Subtype /3D` | lista `/Annots` |
| Flujo `/3DD` con `/Type /3D` y `/Subtype /U3D` o `/PRC` | diccionario del flujo |
| Firma del contenido | `U3D\0` al inicio del U3D; `PRC` al inicio del PRC |
| Vista inicial `/3DV` de tipo `/3DView` con `/C2W` de 12 números, y vistas con nombre `/VA` | diccionarios de vista |
| Activación al abrir la página | `/3DA /A /PO` |
| Imagen de respaldo en la apariencia de la anotación | `/AP /N` → XObject con imagen |
| Página 2 con imagen | recursos de la página 2 |
| Tamaño < 3,5 MB | tamaño del archivo |
| U3D: grupos, piezas con su padre, materiales (difuso) y total de caras | lector de bloques ECMA-363 propio en `verify.py` |
| PRC: nombres del árbol y colores | `describePRC`, el **lector** PRC de Asymptote (código distinto del escritor) |

### 7.2 Resultado

Los 6 PDF de la sección 8 pasan todas las comprobaciones (`out/acrobat/*.verify.json`). Extracto:

- Llamas Grande U3D: grupo `Caja_Llamas_Grande_v2`; piezas `Caja`, `Tapa_electronica`, `Tapa_bisagra`,
  `Pasador`, cada una con su material y difuso igual al del STEP; 39.428 caras, igual que lo teselado.
- Llamas Grande PRC: árbol `Caja_Llamas_Grande_v2` → 4 piezas con nombre; 10 colores en la tabla
  global, que incluyen los 4 difusos del STEP (el resto son ambiente, especular y emisivo).
- Mesa U3D: grupos `Mesa_Hexagonal_6` y `Taburete_1` a `Taburete_6`; 44 piezas con su padre correcto;
  44 materiales; 22.012 caras.
- Las seis: vista inicial `Isometrica` y vistas `Frontal`, `Superior`, `Lateral`; activación `/PO`;
  póster y página 2 con imagen; `qpdf --check` sin errores.
- poppler (`pdftoppm`) dibuja la página 1 con el póster y la página 2 con la imagen: así se verá en un
  visor sin 3D.

### 7.3 Reproducción limpia en Docker (Ubuntu 24.04, sin GPU, sin red)

La imagen compila los conversores y corre la cadena con `--network none`. Esta prueba encontró dos
problemas que en el portátil no aparecían y que ya están corregidos:

1. `IDTFConverter` terminaba con `Exit code = 80000000` sin hacer nada. Causa: el runtime U3D llama a
   `setlocale(LC_CTYPE, "en_US.UTF-8")` y Ubuntu mínimo no trae esa locale. Solución: `locale-gen
   en_US.UTF-8` en la imagen, y un mensaje de error que lo sugiere.
2. `pypdf` estaba solo en dependencias de desarrollo y `verify` fallaba. Pasó a dependencias normales.

### 7.4 Resultado en Docker

Con las correcciones, `scripts/docker_smoke.sh` construye y verifica 6 PDF (Llamas Grande, Mandala
Pequeña y la mesa, en U3D y PRC, tolerancia 0,1 mm): **los 6 pasan `verify`**. VTK no encuentra servidor
X, lo avisa y dibuja el póster fuera de pantalla con Mesa. Los artefactos U3D y PRC tienen **exactamente el
mismo tamaño en bytes** que en el portátil (por ejemplo, Llamas U3D 242.240 B y PRC 538.287 B; mesa
U3D 184.964 B y PRC 328.797 B); solo cambia el JPEG del póster (render por software), por eso los PDF
difieren en menos de 1 KB. Tiempos dentro del contenedor, sin contar el arranque: Llamas U3D 9,9 s,
PRC 4,7 s; Mandala 3,4 s y 2,1 s.

## 8. Lista de comprobación para Acrobat Reader

**Archivos.** Generarlos con `PLANOS=/ruta/a/planos scripts/acrobat_set.sh` (quedan en `out/acrobat/`):
`mandala_pequena_{u3d,prc}.pdf`, `llamas_grande_{u3d,prc}.pdf`, `mesa_hexagonal_6_{u3d,prc}.pdf`.

**Entorno.** Adobe Acrobat Reader de escritorio actualizado en Windows (y, si es posible, macOS). Anotar
la versión (Ayuda > Acerca de).

Para cada uno de los 6 archivos, marcar sí o no:

| # | Paso | Esperado |
| --- | --- | --- |
| 1 | Abrir el PDF. | Si aparece una barra amarilla de contenido 3D desactivado, pulsar Opciones > Confiar en este documento siempre. Anotar si apareció. |
| 2 | Mirar la página 1. | Se ve la imagen y luego el modelo 3D se activa solo (aparece la barra de herramientas 3D). |
| 3 | Arrastrar con el botón izquierdo; rueda para acercar. | El modelo **rota** y se acerca sin saltos. |
| 4 | Comparar la vista inicial con la imagen de la página 2. | Misma orientación (no invertida ni de lado), modelo centrado y entero. |
| 5 | Colores. | Cajas: cuerpo marrón claro, tapa electrónica algo más clara, tapa bisagra más oscura, pasador gris azulado. Mesa: bases negras, tablero y asientos color roble, tornillos gris acero. |
| 6 | Árbol de modelo (panel izquierdo; si no está, icono de árbol en la barra 3D). | Cajas: raíz con el nombre de la caja y 4 piezas con nombre. Mesa: raíz `Mesa_Hexagonal_6`, base, tablero, 6 tornillos y 6 grupos `Taburete_n`. |
| 7 | Desmarcar una pieza (p. ej. `Tapa_bisagra`) y luego un grupo `Taburete_3`. | La pieza o el taburete completo **se ocultan**; al marcar, vuelven. |
| 8 | Menú de vistas de la barra 3D. | Aparecen Isometrica, Frontal, Superior, Lateral; Frontal mira la cara delantera, Superior desde arriba, Lateral desde +X. |
| 9 | Acercar a las ranuras (Llamas) y a las aristas. | Ranuras visibles y continuas; aristas de la caja nítidas; superficies curvas sin bandas; ninguna cara negra o transparente (normales al revés). |
| 10 | Comparar U3D contra PRC del mismo modelo. | Mismo aspecto. Anotar cualquier diferencia de sombreado (el PRC no guarda normales). |
| 11 | Página 2. | Imagen estática y texto de ayuda. |
| 12 | Abrir el mismo PDF en un navegador (Chrome/Edge/Firefox) o el visor del sistema. | Página 1 muestra la imagen (sin error), página 2 también. |
| 13 | Vista previa de impresión. | Se imprime la imagen de la página 1. |
| 14 | Enviar uno como adjunto por correo, descargarlo y abrirlo. | Igual que en 1 a 3 (comprobar la barra amarilla en un archivo descargado). |

Resultado esperado para aprobar un camino: pasos 2 a 9 en "sí" en los tres modelos.

### 8.1 Resultado de la verificación manual (informada por el equipo)

Una persona del equipo abrió los PDF generados (U3D y PRC) en la última versión de Adobe Acrobat Reader
disponible. El número exacto de versión y el sistema operativo no se anotaron. Lo que informó:

| Punto | Resultado |
| --- | --- |
| Apertura | Apareció la barra amarilla de contenido 3D desactivado (paso 1). Confirma el riesgo de la sección 9. |
| Modelo 3D | Funciona: se muestra y se puede explorar. |
| Vistas | Funcionan todas las vistas con nombre (Isometrica, Frontal, Superior, Lateral). |
| Piezas | Se ven las piezas con sus nombres (árbol de modelo). |
| U3D contra PRC (paso 10) | Todos los archivos se ven iguales. No se anotó ninguna diferencia de sombreado. |

Esto cubre en lo esencial los pasos 1 a 10 de la lista. **No se informó** el resultado de los pasos 11 a 14
(página 2, navegadores, impresión y adjunto de correo descargado). Los puntos de detalle (orientación exacta
de cada vista, colores de cada pieza, ocultar y mostrar piezas, ranuras de Llamas al acercar) no se
registraron uno por uno; este registro se basa en el resumen del equipo, no en la lista marcada paso a paso.

## 9. Riesgos y limitaciones

- **Verificación en Acrobat limitada a una persona y una versión.** El equipo confirmó que el 3D, las vistas
  y el árbol de piezas funcionan y que U3D y PRC se ven iguales (sección 8.1). Quedan sin registrar los
  pasos 11 a 14 de la lista y la comprobación en otras versiones de Acrobat o en macOS.
- **Acrobat desactiva el 3D por defecto.** Adobe documenta que la reproducción de 3D está apagada por
  defecto por motivos de seguridad y que el usuario ve una barra amarilla para confiar en el documento
  ([Adobe](https://helpx.adobe.com/ca/acrobat/current/enable-3d-content-pdf.chromeless.html)). **Confirmado
  en la verificación manual: la barra apareció.** Ninguna herramienta lo evita. Por eso la página 1 lo explica, el póster muestra el modelo igual y conviene
  mencionarlo en el texto del correo. Es un riesgo de producto: si Adobe retira el 3D, el PDF queda en
  la imagen.
- **Solo Acrobat de escritorio** muestra el 3D. Navegadores, móviles y Vista Previa muestran el póster.
- **`IDTFConverter` es código C++ antiguo** (SDK de Intel de 2005 mantenido por MeshLab): compila con
  avisos, incluido uno de comportamiento indefinido en `CIFXMesh.cpp`, y es lento con mallas grandes
  (11 a 14 s para 137.000 triángulos). Depende de la locale `en_US.UTF-8`.
- **El escritor PRC de Asymptote** no implementa el teselado comprimido de PRC ni B-rep exacto; por eso
  PRC pesa el doble que U3D aquí. Los archivos PRC con B-rep exacto (HOOPS) serían más fieles.
- **Jerarquía:** se conserva un nivel de sub-ensamblaje bajo la raíz. Las cajas son planas, la mesa usa
  ese nivel. Ensamblajes STEP más profundos (posible en drones) se aplanan a ese nivel.
- **Instancias:** cada instancia se tesela y se guarda por separado (los 30 tornillos de la mesa). U3D y
  PRC permiten compartir una malla entre nodos; no se implementó.
- **Nombres:** en U3D se reemplazan por `_` los caracteres fuera de `[A-Za-z0-9_-]` (por ejemplo `ñ`).
- **Memoria:** unos 0,8 a 0,9 GB por proceso, la mayoría por importar OCP y VTK. Cabe en un runner de CI.
- **Render del póster en CI:** VTK usó EGL en el portátil y en Docker; un runner sin Mesa necesitaría
  `libegl1`/`libosmesa6`.
- **macOS:** no probado como máquina de generación.

## 10. Estimación: portar el macro de muebles de exterior a Python

El macro (`MacroMuebleYPlanos.txt`, 1.027 líneas de VBA) pide forma (rectangular, hexagonal),
capacidad (4, 6, 8), sombrilla (no, abierta, cerrada) y acabado (madera, acero): 2 × 3 × 3 × 2 = 36
combinaciones. Construye piezas con bocetos y extrusiones (en cm), arma el ensamblaje con matrices,
aplica apariencias de la biblioteca de Inventor y genera dos planos 2D. Los planos quedan fuera del
alcance (solo modelo). La captura `Ensamblaje1.png` muestra una mesa con patas en X que este macro no
construye.

| Bloque | Dificultad | Días |
| --- | --- | --- |
| Parámetros, tabla de 36 combinaciones, nombres de pieza y de archivo | simple | 0,5 |
| Mesa hexagonal + taburetes + tornillos (hecha en este spike; falta revisar orientación del hexágono y cotas) | simple | 0,25 |
| Mesa rectangular + 2 bancas (rectángulos, platinas, 8 tornillos por banca) | simple | 0,5 |
| Apariencias de Inventor → colores RGB (roble, acero satinado, negro, tela) | simple | 0,25 |
| **Sombrilla:** mástil, corredera con 8 pestañas orientadas (`DibujarRectOrientado`), varilla, tensor y panel trapezoidal; posición de cada una con `MatrizXZ`/`MatrizXY` (marcos construidos con productos vectoriales), cinemática de la corredera (`sCorr`), dos estados (72° y 2°) con paneles de dimensiones distintas | **costosa** | 2,0 |
| Validación sin Inventor: comparar con las capturas PNG y con cotas calculadas a mano; prueba automática de las 36 combinaciones (construye, verifica, < 3,5 MB) | media | 1,0 |
| Integración en el lote (36 PDF, claves de S3, trabajo de CI) | simple | 0,5 |
| **Total** | | **5 días (rango 4 a 7)** |

Riesgos del port:

- **No hay geometría de referencia.** Sin Inventor solo hay capturas PNG; un error de signo o de unidades
  (cm a mm) puede pasar sin aviso. Mitigación: pruebas con cotas esperadas (alturas 75/45 cm, radios del
  macro) y comparación visual.
- **Marcos de la sombrilla.** `MatrizXZ` arma el eje Y como Z × X y el macro luego gira todo para que +Y
  sea vertical. Portarlo mal deja varillas o paneles girados; es lo primero a probar.
- **Perfiles implícitos de Inventor.** `Profiles.AddForSolid` decide solo qué regiones del boceto son
  sólidas (platina con agujeros, corredera anular); en build123d hay que restar explícitamente.
- **Sombrilla cerrada (2°).** Los paneles quedan casi paralelos al mástil y muy delgados; vigilar caras
  degeneradas en el teselado.
- **Tamaño:** bajo. La mesa con 44 piezas pesa 180 KB (U3D) a 0,1 mm; la sombrilla añade 26 piezas
  simples (mástil, corredera, 8 varillas, 8 tensores, 8 paneles).

## 11. Recomendación

### 11.1 Matriz de puntaje

Pesos: alto = 3, medio = 2. Puntaje de 1 (malo) a 5 (muy bueno). Las opciones comerciales no se
probaron; su puntaje se basa en la documentación y está marcado con (d).

| Criterio (peso) | A: U3D + pikepdf | B: PRC + pikepdf | A con media9 (LaTeX) | HOOPS Publish (d) | Aspose.3D/PDF (d) |
| --- | --- | --- | --- | --- | --- |
| Calidad del modelo 3D: colores, jerarquía (3) | 4 | 4 | 4 | 5 | 3 |
| Tamaño y tope de 3,5 MB (3) | 5 | 4 | 5 | 4 | 3 |
| Linux sin interfaz, repetible en lote (3) | 5 | 5 | 4 | 4 | 3 |
| Licencia y costo (3) | 5 | 4 | 5 | 1 | 2 |
| Esfuerzo y riesgo (2) | 4 | 4 | 3 | 2 | 3 |
| Mantenimiento (2) | 3 | 4 | 4 | 5 | 5 |
| **Total ponderado (máx. 80)** | **71** | **67** | **68** | **56** | **49** |

Justificación breve:

- **Calidad.** A y B conservan nombres, colores y un nivel de grupos, verificado en el archivo. Ninguno
  guarda B-rep exacto; HOOPS sí. Aspose.3D no soporta PRC y no se verificó cómo exporta la jerarquía.
- **Tamaño.** A: Llamas Grande entre 200 y 833 KB en todo el rango. B: el doble (391 KB a 1,6 MB), aún
  muy por debajo del tope. HOOPS escribe PRC comprimido (no medido).
- **Linux en lote.** A y B corrieron en el portátil y en Docker sin GPU ni red. media9 necesita TeX Live.
  HOOPS soporta Linux pero exige gestión de licencias. Aspose exige .NET y Python < 3.14.
- **Licencia.** A: Apache-2.0, MIT, BSD, MPL-2.0. B añade LGPL-3.0 en un ejecutable aparte, compatible
  con un proyecto de curso pero con obligaciones de redistribución. HOOPS: cotización y trámite. Aspose:
  US$799 + US$1.199 por desarrollador.
- **Esfuerzo.** A y B ya existen como prueba de concepto; queda pasarlos al worker. media9 añade plantilla
  y TeX. HOOPS es un SDK C++ grande.
- **Mantenimiento.** U3D es un formato congelado (ECMA-363) y el conversor tiene poca actividad (último
  release 2025-09). El escritor PRC vive en Asymptote, que está activo. Los comerciales tienen soporte.

### 11.2 Camino recomendado

**Camino A: STEP o build123d → OCP → U3D con `IDTFConverter` → PDF con pikepdf**, con tolerancia de
0,05 a 0,1 mm, normales incluidas y sin decimación. El camino B (`-f prc`) comparte el 90 % del código y
queda como respaldo.

**Decisión tras la verificación manual:** en Acrobat Reader los PDF U3D y PRC se ven iguales (sección 8.1),
así que se elige **U3D**: pesa la mitad, evita la licencia LGPL del escritor PRC y no necesita el binario
`mesh2prc`. PRC solo se retomaría si una versión futura de Acrobat mostrara problemas con U3D.

Siguientes pasos sugeridos, fuera de este spike:

1. ~~Pasar la lista de la sección 8 en Acrobat Reader y decidir entre U3D y PRC.~~ Hecho (sección 8.1); se elige U3D.
2. Mover el código a un módulo del worker (lote fuera de línea), con un proceso por lote y subida a S3.
3. Portar el macro de exterior (sección 10) y añadir muebles de interior sobre el mismo frente.
4. Pedir a quien diseña los chasis de drones STEP AP214/AP242 con colores y nombres, y probar ensamblajes
   más profundos.

## 12. Qué no se pudo medir o verificar

- Los pasos 11 a 14 de la lista de Acrobat (página 2, navegadores, impresión, adjunto descargado) y el
  detalle paso a paso de los pasos 3 a 9; la verificación manual (sección 8.1) fue un resumen del equipo.
- Otras versiones de Acrobat Reader y macOS.
- El tamaño y la calidad con HOOPS Publish, Aspose, media9, PyMeshLab y Open3D (no instalados).
- macOS como máquina de generación y Acrobat en macOS.
- Que el correo con Brevo acepte el adjunto (no se tocó el backend ni se envió correo).

## 13. Resumen

1. Camino recomendado: STEP o build123d → OCP (teselado por pieza) → U3D con `IDTFConverter` → PDF con pikepdf; PRC (Asymptote) queda como respaldo con el mismo código.
2. Todo es libre (Apache-2.0, MIT, BSD, MPL-2.0; LGPL-3.0 solo en la variante PRC), corre en Linux sin interfaz y se reprodujo en Docker sin GPU ni red.
3. El PDF trae anotación 3D con nombres y colores por pieza, grupos, 4 vistas, árbol de modelo abierto, póster y página 2 de respaldo; verificado con pypdf, un lector U3D propio y `describePRC`.
4. Llamas Grande a 0,1 mm: 39.428 triángulos, 271 KB (U3D) o 574 KB (PRC); a 0,01 mm, 833 KB o 1,6 MB. Todo muy por debajo de 3,5 MB.
5. Mínimo aceptable de Llamas Grande: 0,2 mm, 229 KB en U3D (468 KB en PRC); con 0,5 mm las ranuras se facetan y con 1,0 mm se cortan.
6. La decimación no hace falta y deforma el borde de la caja desde el 50 %; la tolerancia de teselado basta.
7. Las 15 cajas y la mesa se generan en unos 2 minutos en serie, con menos de 0,9 GB de RAM por proceso.
8. Portar el macro de exterior: unos 5 días (4 a 7); la sombrilla (marcos y dos estados) se lleva 2 días.
9. Verificado en Acrobat Reader por el equipo: el 3D, las vistas y el árbol de piezas funcionan, y U3D y PRC se ven iguales; se elige U3D. Acrobat muestra la barra amarilla de confianza (confirmado), y el conversor U3D es código antiguo que necesita la locale `en_US.UTF-8`.
10. Siguiente paso: integrar el lote en una herramienta separada del worker y portar el macro de exterior.
