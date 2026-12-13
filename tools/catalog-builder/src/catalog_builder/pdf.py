"""Assemble the catalogue PDF: technical drawing sheets, then the 3D annotation (U3D) with named views.

With a ``Drawing`` the document is: sheet 1 the general drawing (three orthographic views with overall
dimensions, isometric view, configuration and title block), then the parts list, and last the interactive
3D page. Without one (older callers and tests) it is the 3D page plus a static fallback page.

Written directly against ISO 32000-1 section 13.6 (3D Artwork) with pikepdf (MPL-2.0), no LaTeX.
"""

from __future__ import annotations

import io
import zlib
from dataclasses import dataclass
from pathlib import Path

import pikepdf
from pikepdf import Array, Dictionary, Name, Stream
from PIL import Image

from catalog_builder.drawing import Drawing, add_drawing_pages, font_resources
from catalog_builder.mesh import Model
from catalog_builder.views import FOV_DEG, VIEWS, c2w

PAGE_W, PAGE_H = 842.0, 595.0  # A4 landscape, points
MARGIN = 36.0


@dataclass(frozen=True)
class DocText:
    title: str
    subtitle: str = ""


def _pdf_text(s: str) -> bytes:
    """Literal string for a content stream with a WinAnsi-encoded standard font."""
    raw = s.encode("cp1252", errors="replace")
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def _text(x: float, y: float, size: float, s: str) -> bytes:
    return b"BT /F1 %.1f Tf %.2f %.2f Td " % (size, x, y) + _pdf_text(s) + b" Tj ET\n"


def png_to_jpeg(png: Path, jpg: Path, quality: int = 85) -> Path:
    """Convert the rendered poster to the JPEG stored in the bucket and embedded in the PDF as is."""
    with Image.open(png) as img:
        img.convert("RGB").save(jpg, format="JPEG", quality=quality, optimize=True)
    return jpg


def _jpeg_xobject(pdf: pikepdf.Pdf, jpg: Path) -> tuple[Stream, int, int]:
    data = jpg.read_bytes()
    with Image.open(io.BytesIO(data)) as img:
        width, height = img.width, img.height
    xobj = Stream(pdf, data)
    xobj.Type = Name.XObject
    xobj.Subtype = Name.Image
    xobj.Width, xobj.Height = width, height
    xobj.ColorSpace = Name.DeviceRGB
    xobj.BitsPerComponent = 8
    xobj.Filter = Name.DCTDecode
    return xobj, width, height


def _fit(w: int, h: int, box_w: float, box_h: float) -> tuple[float, float]:
    s = min(box_w / w, box_h / h)
    return w * s, h * s


def _view_dict(pdf: pikepdf.Pdf, model: Model, index: int) -> pikepdf.Object:
    view = VIEWS[index]
    matrix, distance = c2w(model, view)
    return pdf.make_indirect(
        Dictionary(
            Type=Name("/3DView"),
            XN=pikepdf.String(view.name),
            IN=pikepdf.String(view.name),
            MS=Name.M,
            C2W=Array([round(float(v), 6) for v in matrix]),
            CO=round(float(distance), 4),
            P=Dictionary(Subtype=Name.P, FOV=FOV_DEG, PS=Name.Min),
            BG=Dictionary(Type=Name("/3DBG"), Subtype=Name.SC, C=Array([1, 1, 1])),
            LS=Dictionary(Type=Name("/3DLightingScheme"), Subtype=Name.CAD),
            RM=Dictionary(Type=Name("/3DRenderMode"), Subtype=Name.Solid),
        )
    )


def build_pdf(
    model: Model,
    artwork: Path,
    poster_jpg: Path,
    out: Path,
    text: DocText,
    drawing: Drawing | None = None,
) -> Path:
    data = artwork.read_bytes()
    pdf = pikepdf.new()
    fonts = font_resources(pdf)
    font = fonts.F1
    sheets = add_drawing_pages(pdf, model, drawing, fonts) if drawing is not None else 0
    image, iw, ih = _jpeg_xobject(pdf, poster_jpg)
    image = pdf.make_indirect(image)

    # 3D stream. Flate only when it pays off.
    packed = zlib.compress(data, 9)
    stream = Stream(pdf, packed if len(packed) < 0.95 * len(data) else data)
    if len(packed) < 0.95 * len(data):
        stream.Filter = Name.FlateDecode
    stream.Type = Name("/3D")
    stream.Subtype = Name.U3D
    views = [_view_dict(pdf, model, i) for i in range(len(VIEWS))]
    stream.VA = Array(views)
    stream.DV = 0
    stream_ref = pdf.make_indirect(stream)

    # Page 1: title, 3D annotation (with the static image as its appearance), usage hint.
    top = PAGE_H - MARGIN
    box = (MARGIN, MARGIN + 30, PAGE_W - MARGIN, top - 50)
    bw, bh = box[2] - box[0], box[3] - box[1]
    pw, ph = _fit(iw, ih, bw, bh)
    poster = Stream(
        pdf,
        b"q 1 1 1 rg 0 0 %.3f %.3f re f Q q %.3f 0 0 %.3f %.3f %.3f cm /Im0 Do Q\n"
        % (bw, bh, pw, ph, (bw - pw) / 2, (bh - ph) / 2),
    )
    poster.Type = Name.XObject
    poster.Subtype = Name.Form
    poster.BBox = Array([0, 0, bw, bh])
    poster.Resources = Dictionary(XObject=Dictionary(Im0=image))
    poster = pdf.make_indirect(poster)

    subtitle = text.subtitle if not sheets else f"{text.subtitle}  ·  Hoja {sheets} de {sheets}"
    content1 = (
        _text(MARGIN, top - 18, 18, text.title)
        + _text(MARGIN, top - 36, 10, subtitle)
        + _text(
            MARGIN,
            MARGIN + 18,
            9,
            "Modelo 3D interactivo: haga clic y arrastre para girar. Requiere Adobe Acrobat Reader de escritorio.",
        )
        + _text(
            MARGIN,
            MARGIN + 6,
            9,
            "Si Acrobat muestra una barra amarilla de contenido 3D desactivado, pulse Opciones > Confiar "
            "en este documento. Otros visores muestran solo esta imagen.",
        )
    )
    page1 = pdf.add_blank_page(page_size=(PAGE_W, PAGE_H))
    page1.Contents = pdf.make_indirect(Stream(pdf, content1))
    page1.Resources = Dictionary(Font=Dictionary(F1=font))
    annot = pdf.make_indirect(
        Dictionary(
            Type=Name.Annot,
            Subtype=Name("/3D"),
            Rect=Array(list(box)),
            Contents=pikepdf.String(f"Modelo 3D: {text.title}"),
            NM=pikepdf.String("modelo3d"),
            F=4,
            P=page1.obj,
            AP=Dictionary(N=poster),
        )
    )
    # Keys starting with a digit cannot be Python keyword arguments; set them explicitly.
    annot[Name("/3DD")] = stream_ref
    annot[Name("/3DV")] = views[0]
    # Activate when the page opens, show the toolbar and the model tree (NP) so parts can be hidden.
    annot[Name("/3DA")] = Dictionary(A=Name.PO, D=Name.PC, DIS=Name.I, TB=True, NP=True)
    annot[Name("/3DI")] = True
    page1.Annots = pdf.make_indirect(Array([annot]))

    if drawing is not None:
        # The drawing sheets already show the model without 3D support: no separate fallback page.
        _finish(pdf, text, out)
        return out

    # Page 2: plain static view for viewers without 3D support.
    page2 = pdf.add_blank_page(page_size=(PAGE_W, PAGE_H))
    w2, h2 = _fit(iw, ih, PAGE_W - 2 * MARGIN, PAGE_H - 2 * MARGIN - 70)
    content2 = (
        _text(MARGIN, top - 18, 16, f"{text.title} (vista estática)")
        + _text(
            MARGIN,
            top - 36,
            10,
            "Esta imagen se muestra para los visores que no soportan PDF 3D (navegadores, móviles, Vista Previa).",
        )
        + b"q %.3f 0 0 %.3f %.3f %.3f cm /Im0 Do Q\n" % (w2, h2, (PAGE_W - w2) / 2, MARGIN + 20)
        + _text(MARGIN, MARGIN, 9, f"Piezas: {', '.join(p.name for p in model.parts[:12])}"[:160])
    )
    page2.Contents = pdf.make_indirect(Stream(pdf, content2))
    page2.Resources = Dictionary(Font=Dictionary(F1=font), XObject=Dictionary(Im0=image))

    _finish(pdf, text, out)
    return out


def _finish(pdf: pikepdf.Pdf, text: DocText, out: Path) -> None:
    pdf.docinfo["/Title"] = text.title
    pdf.docinfo["/Producer"] = "catalog-builder (pikepdf)"
    pdf.Root.PageMode = Name.UseNone
    # U3D needs PDF 1.6. The 3D stream is left as is (its own filter decides); the drawing streams are small.
    pdf.save(out, min_version="1.6", compress_streams=False, deterministic_id=True)
