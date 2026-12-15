from __future__ import annotations

import math
from collections.abc import Sequence

from build123d import (
    Axis,
    Compound,
    Edge,
    Face,
    Plane,
    RectangleRounded,
    Shape,
    Solid,
    Vector,
    Wire,
)

DISENOS = ("Rombos", "Mandala", "Floral", "Abanico", "Llamas")

# Colores de cada pieza (RGB 0..1). Son los mismos que usaba exportar_step en el script original.
COLORES = {
    "Caja": (0.80, 0.62, 0.40),
    "Tapa_electronica": (0.86, 0.68, 0.45),
    "Tapa_bisagra": (0.72, 0.52, 0.32),
    "Pasador": (0.60, 0.60, 0.65),
}


def validar(largo: float, ancho: float, alto: float, espesor: float, diseno: str) -> None:
    if diseno not in DISENOS:
        raise ValueError(f"Diseño no válido: {diseno}. Opciones: {', '.join(DISENOS)}")
    if not 1.5 <= espesor <= 10:
        raise ValueError("El espesor debe estar entre 1.5 y 10 mm")
    if largo < 20 * espesor or ancho < 20 * espesor:
        raise ValueError(f"Largo y ancho deben ser al menos {20 * espesor:g} mm")
    if alto < 12 * espesor:
        raise ValueError(f"El alto debe ser al menos {12 * espesor:g} mm")
    if max(largo, ancho, alto) > 600:
        raise ValueError("Medida máxima: 600 mm")


def limitar(x: float, a: float, b: float) -> float:
    return max(a, min(b, x))


def celdas(aw: float, ah: float, lwf: float) -> tuple[list[float], float]:
    ow, oh = aw - 4 * lwf, ah - 4 * lwf
    n = max(1, round(ow / oh))
    cw = ow / n
    return [-ow / 2 + (k + 0.5) * cw for k in range(n)], min(cw, oh)


# ------------------------------------------------------------------ helpers de bajo nivel (build123d)


def _box(x1: float, x2: float, y1: float, y2: float, z1: float, z2: float) -> Solid:
    """Caja alineada a los ejes entre las esquinas opuestas (x1,y1,z1) y (x2,y2,z2)."""
    return Solid.make_box(
        abs(x2 - x1), abs(y2 - y1), abs(z2 - z1), Plane(origin=(min(x1, x2), min(y1, y2), min(z1, z2)))
    )


def _cyl(r: float, h: float, base: tuple[float, float, float], axis: tuple[float, float, float]) -> Solid:
    """Cilindro con el disco base centrado en ``base`` y eje ``axis``."""
    return Solid.make_cylinder(r, h, Plane(origin=base, z_dir=axis))


def _prism(wire: Wire, hz: float, z0: float, holes: Sequence[Wire] = ()) -> Solid:
    """Extruye la cara del ``wire`` (con agujeros opcionales) desde z=z0 por una altura hz en +Z."""
    face = Face(wire, list(holes)).moved(Plane(origin=(0, 0, z0)))
    return Solid.extrude(face, Vector(0, 0, hz))


class Grabado:
    """Formas que se restan de la pared. Eje x horizontal, y vertical, z hacia afuera."""

    def __init__(self, espesor: float) -> None:
        self.T = espesor
        self.D = espesor / 2
        self.EXT = 0.3
        self.HZ = self.D + self.EXT
        # Las caras se construyen en el plano z = -D y se extruyen HZ hacia +Z (como el workplane offset).
        self.Z0 = -self.D

    def _poly_wire(self, pts: Sequence[tuple[float, float]]) -> Wire:
        return Wire.make_polygon([(x, y, self.Z0) for x, y in pts], close=True)

    def _circ_wire(self, cx: float, cy: float, r: float) -> Wire:
        return Wire.make_circle(r, Plane(origin=(cx, cy, self.Z0)))

    def _ellipse_wire(self, cx: float, cy: float, a: float, b: float) -> Wire:
        return Wire.make_ellipse(a, b, Plane(origin=(cx, cy, self.Z0)))

    def circ(self, cx: float, cy: float, r: float) -> Solid:
        return _prism(self._circ_wire(cx, cy, r), self.HZ, self.Z0)

    def anillo(self, cx: float, cy: float, r: float, lw: float) -> Solid:
        outer = self._circ_wire(cx, cy, r)
        inner = self._circ_wire(cx, cy, max(r - lw, 0.05))
        return _prism(outer, self.HZ, self.Z0, holes=[inner])

    def poly(self, pts: Sequence[tuple[float, float]]) -> Solid:
        return _prism(self._poly_wire(pts), self.HZ, self.Z0)

    def rect(self, x1: float, y1: float, x2: float, y2: float) -> Solid:
        return self.poly([(x1, y1), (x2, y1), (x2, y2), (x1, y2)])

    def rombo(self, cx: float, cy: float, r: float) -> Solid:
        return self.poly([(cx, cy + r), (cx + r, cy), (cx, cy - r), (cx - r, cy)])

    def rombo_anillo(self, cx: float, cy: float, r: float, lw: float) -> Solid:
        return self.rombo(cx, cy, r).cut(self.rombo(cx, cy, r - lw * 1.4142))

    def rect_red(self, aw: float, ah: float, yc: float, rad: float) -> Solid:
        if rad > 0.2:
            # RectangleRounded entrega una cara (un solo Face) ya redondeada, centrada en el origen;
            # la llevamos al centro y al plano z=Z0 y la extruimos. (fillet() devolvería un Compound,
            # que Solid.extrude no acepta.)
            r = min(rad, aw / 2 - 1e-3, ah / 2 - 1e-3)
            face = RectangleRounded(aw, ah, r).faces()[0].moved(Plane(origin=(0, yc, self.Z0)))
            return Solid.extrude(face, Vector(0, 0, self.HZ))
        return self.rect(-aw / 2, yc - ah / 2, aw / 2, yc + ah / 2)

    def marco(self, aw: float, ah: float, yc: float, lw: float, rad: float = 0.0) -> Solid:
        return self.rect_red(aw, ah, yc, rad).cut(
            self.rect_red(aw - 2 * lw, ah - 2 * lw, yc, max(rad - lw, 0))
        )

    @staticmethod
    def girar(shape: Solid, ang: float, cx: float, cy: float) -> Solid:
        return shape.rotate(Axis.Z, ang).translate(Vector(cx, cy, 0))

    def petalo(self, cx: float, cy: float, rc: float, a: float, b: float, ang: float) -> Solid:
        wire = self._ellipse_wire(rc, 0, a, b)
        e = _prism(wire, self.HZ, self.Z0)
        return self.girar(e, ang, cx, cy)

    def ranura(self, cx: float, cy: float, r0: float, r1: float, w: float, ang: float) -> Solid:
        return self.girar(self.rect(r0, -w / 2, r1, w / 2), ang, cx, cy)

    def estrella(self, cx: float, cy: float, ro: float, ri: float, n: int = 4) -> Solid:
        pts = []
        for k in range(2 * n):
            r = ro if k % 2 == 0 else ri
            a = math.pi / 2 + k * math.pi / n
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        return self.poly(pts)

    def mandala(self, aw: float, ah: float, yc: float) -> list[Solid]:
        lwf = limitar(0.03 * min(aw, ah), 0.9, 1.8)
        out = [self.marco(aw, ah, yc, lwf)]
        xs, s = celdas(aw, ah, lwf)
        lw = limitar(0.03 * s, 0.8, 1.5)
        for cx in xs:
            out += [
                self.anillo(cx, yc, 0.44 * s, lw),
                self.anillo(cx, yc, 0.33 * s, lw),
                self.estrella(cx, yc, 0.25 * s, 0.11 * s),
            ]
            for sx in (-1, 1):
                for sy in (-1, 1):
                    out.append(self.circ(cx + sx * 0.46 * s, yc + sy * 0.46 * s, 0.03 * s))
        return out

    def rombos(self, aw: float, ah: float, yc: float) -> list[Solid]:
        lwf = limitar(0.03 * min(aw, ah), 0.9, 1.8)
        out = [self.marco(aw, ah, yc, lwf), self.marco(aw - 5 * lwf, ah - 5 * lwf, yc, lwf * 0.6)]
        xs, s = celdas(aw - 3 * lwf, ah - 3 * lwf, lwf)
        lw = limitar(0.03 * s, 0.8, 1.5)
        for cx in xs:
            out += [
                self.rombo_anillo(cx, yc, 0.47 * s, lw),
                self.rombo_anillo(cx, yc, 0.34 * s, lw),
                self.rombo_anillo(cx, yc, 0.21 * s, lw),
                self.rombo(cx, yc, 0.07 * s),
            ]
            for sx in (-1, 1):
                for sy in (-1, 1):
                    out.append(self.rombo(cx + sx * 0.38 * s, yc + sy * 0.38 * s, 0.075 * s))
        return out

    def floral(self, aw: float, ah: float, yc: float) -> list[Solid]:
        lwf = limitar(0.03 * min(aw, ah), 0.9, 1.8)
        out = [self.marco(aw, ah, yc, lwf, rad=0.12 * min(aw, ah))]
        xs, s = celdas(aw, ah, lwf)
        lw = limitar(0.03 * s, 0.8, 1.5)
        for cx in xs:
            out += [self.circ(cx, yc, 0.055 * s), self.anillo(cx, yc, 0.15 * s, lw)]
            for k in range(8):
                out.append(self.petalo(cx, yc, 0.31 * s, 0.16 * s, 0.05 * s, k * 45))
                a = math.radians(22.5 + 45 * k)
                out.append(self.circ(cx + 0.40 * s * math.cos(a), yc + 0.40 * s * math.sin(a), 0.022 * s))
        return out

    def abanico(self, aw: float, ah: float, yc: float) -> list[Solid]:
        lwf = limitar(0.03 * min(aw, ah), 0.9, 1.8)
        out = [self.marco(aw, ah, yc, lwf)]
        for sx in (-1, 1):
            for sy in (-1, 1):
                out.append(self.rombo(sx * (aw / 2 - 3.2 * lwf), yc + sy * (ah / 2 - 3.2 * lwf), 1.2 * lwf))
        xs, s = celdas(aw, ah, lwf)
        lw = limitar(0.03 * s, 0.8, 1.5)
        for cx in xs:
            out.append(self.anillo(cx, yc, 0.11 * s, lw))
            for q in range(4):
                for j in range(7):
                    out.append(self.ranura(cx, yc, 0.16 * s, 0.46 * s, lw * 1.1, q * 90 + 12 + 11 * j))
            for ang in (0, 90, 180, 270):
                a = math.radians(ang)
                out.append(self.rombo(cx + 0.34 * s * math.cos(a), yc + 0.34 * s * math.sin(a), 0.05 * s))
        return out

    @staticmethod
    def puntos_llama(
        cx: float, y0: float, h: float, w: float, sway: float, N: int = 14
    ) -> tuple[tuple[float, float], list[tuple[float, float]], list[tuple[float, float]]]:
        ts = [0.5 - 0.5 * math.cos(math.pi * i / N) for i in range(N + 1)]

        def ancho(t: float) -> float:
            return float(w * 1.55 * math.sqrt(t) * (1 - t) ** 1.25)

        def eje(t: float) -> float:
            return float(sway * w * t**1.6 * (0.75 + 0.5 * math.sin(2.6 * math.pi * t)))

        der = [(cx + eje(t) + ancho(t), y0 + t * h) for t in ts[1:]]
        izq = [(cx + eje(t) - ancho(t), y0 + t * h) for t in reversed(ts[1:-1])]
        return (cx, y0), der, izq

    def _llama_wire(self, cx: float, y0: float, h: float, w: float, sway: float) -> Wire:
        base, der, izq = self.puntos_llama(cx, y0, h, w, sway)
        # Dos splines (lado derecho y lado izquierdo) cerrados por el vértice de la base, igual que el
        # moveTo(base).spline(der).spline(izq).close() del original.
        pts_der = [base, *der]
        pts_izq = [der[-1], *izq, base]
        right = Edge.make_spline([(x, y, self.Z0) for x, y in pts_der])
        left = Edge.make_spline([(x, y, self.Z0) for x, y in pts_izq])
        return Wire([right, left])

    def llama(self, cx: float, y0: float, h: float, w: float, sway: float) -> Solid:
        return _prism(self._llama_wire(cx, y0, h, w, sway), self.HZ, self.Z0)

    def llama_anillo(self, cx: float, y0: float, h: float, w: float, sway: float, lw: float) -> Solid:
        exterior = self.llama(cx, y0, h, w, sway)
        interior = self.llama(cx, y0 + lw * 1.2, h - lw * 2.6, w - lw * 0.75, sway * 0.95)
        return exterior.cut(interior)

    def llamas(self, aw: float, ah: float, yc: float) -> list[Solid]:
        lw = limitar(0.03 * ah, 0.8, 1.6)
        y0 = yc - ah / 2
        out = [self.rect(-aw / 2, y0, aw / 2, y0 + lw * 1.4)]
        n = max(1, round(aw / (0.50 * ah)))
        if n % 2 == 0:
            n += 1
        cw = aw / n
        mid = (n - 1) / 2
        yb = y0 + lw * 0.7
        for i in range(n):
            cx = -aw / 2 + (i + 0.5) * cw
            dist = abs(i - mid) / max(mid, 1)
            h = (ah - lw * 0.7) * (0.97 - 0.30 * dist)
            w = cw * 0.52
            lado = 0 if i == mid else (1 if i > mid else -1)
            sway = 0.30 * lado if lado else 0.18
            out.append(self.llama_anillo(cx, yb, h, w, sway, lw * 1.15))
            out.append(self.llama(cx, yb + 0.16 * h, 0.46 * h, w * 0.46, sway * 0.9))
            for sd in (-1, 1):
                out.append(self.llama(cx + sd * 0.40 * cw, yb, 0.50 * h, w * 0.42, sd * 0.85))
            if i < n - 1:
                ex = cx + cw / 2
                sg = 1 if i >= mid else -1
                out.append(self.circ(ex + sg * 0.05 * cw, yb + 0.30 * h, 0.012 * ah + 0.35))
                out.append(self.circ(ex - sg * 0.04 * cw, yb + 0.46 * h, 0.010 * ah + 0.30))
        for sx in (-1, 1):
            out.append(self.circ(sx * (aw / 2 - 0.08 * cw), y0 + 0.52 * ah, 0.012 * ah + 0.4))
            out.append(self.circ(sx * (aw / 2 - 0.16 * cw), y0 + 0.70 * ah, 0.010 * ah + 0.3))
        return out

    def muescas(self, Lf: float, H: float, impar: bool) -> list[Solid]:
        T, EXT = self.T, self.EXT
        n = max(3, int(H // 8))
        if n % 2 == 0:
            n += 1
        hs = H / n
        out = []
        for i in range(n):
            if (i % 2 == 1) == impar:
                out.append(self.rect(Lf / 2 - T, i * hs, Lf / 2 + EXT, (i + 1) * hs))
                out.append(self.rect(-Lf / 2 - EXT, i * hs, -Lf / 2 + T, (i + 1) * hs))
        nb = max(1, int(Lf // 16))
        bw = Lf / (2 * nb + 1)
        for k in range(nb):
            x1 = -Lf / 2 + (2 * k + 1) * bw
            out.append(self.rect(x1, -EXT, x1 + bw, T))
        return out


# Planos de cada cara (igual que el original: x local horizontal, y local vertical, normal hacia afuera).
def planos_cara(L: float, W: float) -> list[Plane]:
    return [
        Plane(origin=(0, -W / 2, 0), x_dir=(1, 0, 0), z_dir=(0, -1, 0)),
        Plane(origin=(0, W / 2, 0), x_dir=(-1, 0, 0), z_dir=(0, 1, 0)),
        Plane(origin=(L / 2, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0)),
        Plane(origin=(-L / 2, 0, 0), x_dir=(0, -1, 0), z_dir=(-1, 0, 0)),
    ]


def unir(shapes: Sequence[Shape]) -> Shape:
    # une los cortadores en uno solo, si no la resta falla cuando se solapan
    acc = shapes[0]
    if len(shapes) > 1:
        acc = acc.fuse(*shapes[1:])
    return acc.clean()


def generar_caja(
    diseno: str, largo: float, ancho: float, alto: float, espesor: float = 3.0
) -> dict[str, Shape]:
    """``alto`` es la altura exterior total con la tapa cerrada.

    Devuelve un dict ``{nombre: Solid}`` con Caja, Tapa_electronica, Tapa_bisagra y Pasador.
    ``diseno`` llega con la primera letra en mayúscula (uno de ``DISENOS``).
    """
    validar(largo, ancho, alto, espesor, diseno)
    L, W, T = float(largo), float(ancho), float(espesor)
    k = T / 3
    g = Grabado(T)
    disenar = getattr(g, diseno.lower())

    Hw = alto - T
    Htot = Hw - 2.0
    esp_tapa = 2 * T
    holgura = 0.1 * T
    esp_tope = 2.5 * k

    # Cuerpo hueco: caja exterior menos el vaciado interior.
    exterior = _box(-L / 2, L / 2, -W / 2, W / 2, 0, Hw)
    hueco = _box(-(L / 2 - T), L / 2 - T, -(W / 2 - T), W / 2 - T, T, Hw)
    cuerpo: Shape = exterior.cut(hueco)

    cortes: list[Shape] = []
    cache: dict[tuple[float, bool], Shape] = {}
    for i, pl in enumerate(planos_cara(L, W)):
        Lf = L if i < 2 else W
        impar = i < 2
        if (Lf, impar) not in cache:
            aw, ah = Lf - 4 * T, Hw - 3 * T
            cache[(Lf, impar)] = unir(g.muescas(Lf, Hw, impar) + disenar(aw, ah, 2 * T + ah / 2))
        cortes.append(cache[(Lf, impar)].moved(pl))
    cuerpo = cuerpo.cut(*cortes)

    z1 = Htot - esp_tapa
    z0 = z1 - esp_tope
    ox, oy = L / 2 - T + 0.3, W / 2 - T + 0.3
    tope = _box(-ox, ox, -oy, oy, z0, z1).cut(
        _box(-(L / 2 - 2 * T), L / 2 - 2 * T, -(W / 2 - 2 * T), W / 2 - 2 * T, z0 - 1, z1 + 1)
    )
    cuerpo = cuerpo.fuse(tope).clean()

    rk, sep, hol, n = 3.2 * k, 0.4, 0.3, 5
    Lh = round(0.62 * L)
    kw = (Lh - (n - 1) * sep) / n
    yax = W / 2 + hol + rk
    nud_caja: list[Shape] = []
    nud_tapa: list[Shape] = []
    for i in range(n):
        xa = -Lh / 2 + i * (kw + sep)
        xb = xa + kw
        c = _cyl(rk, kw, (xa, yax, Hw), (1, 0, 0))
        if i % 2 == 0:
            nud_caja.append(c.fuse(_box(xa, xb, W / 2 - 0.6, yax, Hw - 2.6 * k, Hw - 0.3)))
        else:
            nud_tapa.append(c.fuse(_box(xa, xb, W / 2 - 0.5, yax, Hw, Hw + T)))
    agujero = _cyl(k + 0.1, Lh + 2, (-Lh / 2 - 1, yax, Hw), (1, 0, 0))
    pasador = _cyl(k, Lh - 0.4, (-Lh / 2 + 0.2, yax, Hw), (1, 0, 0))
    cuerpo = cuerpo.fuse(*nud_caja).cut(agujero).clean()

    # Tapa electrónica: tapa que encaja dentro con holgura, con el grabado restado en su cara superior.
    tapa_e: Shape = _box(
        -(L / 2 - T - holgura),
        L / 2 - T - holgura,
        -(W / 2 - T - holgura),
        W / 2 - T - holgura,
        Htot - esp_tapa,
        Htot,
    )
    grabado_tapa = unir(disenar(L - 4 * T, W - 4 * T, 0)).moved(
        Plane(origin=(0, 0, Htot), x_dir=(1, 0, 0), z_dir=(0, 0, 1))
    )
    tapa_e = tapa_e.cut(grabado_tapa)

    # Tapa con bisagra: placa superior con el agujero del mecanismo y los nudillos de la bisagra.
    placa: Shape = _box(-L / 2, L / 2, -W / 2, W / 2, Hw, Hw + T)
    placa = placa.cut(_cyl(7.0 * k, T + 2, (0, -W / 2, Hw - 1), (0, 0, 1)))
    tapa_b = placa.fuse(*nud_tapa).cut(agujero).clean()

    return {
        "Caja": _solid(cuerpo),
        "Tapa_electronica": _solid(tapa_e),
        "Tapa_bisagra": _solid(tapa_b),
        "Pasador": _solid(pasador),
    }


def _solid(shape: Shape) -> Shape:
    """Colapsa el resultado de una operación booleana a una sola pieza (un Solid, o un Compound de
    varias regiones). El pipeline solo lee label, color y wrapped, que existen en ambos."""
    if isinstance(shape, Solid):
        return shape
    solids = shape.solids()
    if len(solids) == 1:
        return solids[0]
    # Varias regiones: las unimos en un Compound tratado como una pieza por el pipeline.
    return Compound(list(solids))
