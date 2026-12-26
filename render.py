#!/usr/bin/env python3
"""Dibuja la pantalla aprobada tablero_medio_b, 800x480, PNG de 1 bit (solo negro y blanco).

Es el diseño de byos-probook (estilo tablero_medio_b): arriba S&P 500, Nasdaq, MEP, CCL y BTC;
abajo hasta 10 acciones con minigráfico; fecha y hora chicas a la derecha.
Solo precios. No conoce cantidades ni cuentas.
"""
import datetime as dt, os, struct, zlib
from PIL import Image, ImageDraw, ImageFont

AQUI = os.path.dirname(os.path.abspath(__file__))
FD = os.path.join(AQUI, "fonts")
W, H = 800, 480
try:
    from zoneinfo import ZoneInfo
    ART = ZoneInfo("America/Argentina/Buenos_Aires")
except Exception:
    ART = dt.timezone(dt.timedelta(hours=-3))
MINUS = "\u2212"
UMBRAL = 160   # los glifos se dibujan suavizados y se cortan acá: queda más parejo que sin suavizado

_fcache = {}
def F(name, size):
    k = (name, size)
    if k not in _fcache:   # BASIC: mismo resultado en cualquier PC (con o sin libraqm)
        _fcache[k] = ImageFont.truetype(os.path.join(FD, name + ".ttf"), size, layout_engine=ImageFont.Layout.BASIC)
    return _fcache[k]

# ---------- formato es-AR ----------
def miles(v, d):
    s = f"{abs(v):,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return (MINUS if v < 0 and round(abs(v), d) != 0 else "") + s

def kind(a):
    return {"fx_ar": "fx_ars", "divisa": "eurusd"}.get(a.get("clase"), "acc")

def precio(a):
    v = a.get("precio")
    if v is None: return "—"
    k = kind(a)
    if k == "fx_ars": return miles(v, 0) if v >= 100 else miles(v, 2)
    if k == "eurusd": return miles(v, 4)
    return miles(v, 0) if v >= 10000 else miles(v, 2)

def moneda_pre(a):
    return {"EUR": "€ ", "CHF": "CHF "}.get(a.get("moneda") or "", "")

def pct(v, d=2, signo=True):
    if v is None: return "—"
    s = miles(abs(v), d)
    if not signo: return s + "%"
    return ("+" if v > 0 else (MINUS if v < 0 else "")) + s + "%"

def vacio(id_, nombre=None):
    return {"id": id_, "nombre": nombre or id_, "precio": None, "var_pct": None, "serie": [], "stale": True, "as_of": None, "clase": "accion"}

def buscar(data, grupo, id_):
    return next((x for x in data.get(grupo, []) if x.get("id") == id_), vacio(id_))

def ahora_data(data):
    try: return dt.datetime.fromisoformat(data["generated_at"]).astimezone(ART)
    except Exception: return dt.datetime.now(ART)

def viejos(data):
    out = []
    for g in ("indices", "acciones", "fx"):
        for a in data.get(g, []):
            if a.get("precio") is None or a.get("stale"): out.append(a)
    return out

# ---------- lienzo ----------
class Lienzo:
    """Dibuja en L y al final se corta a 1 bit. Todo es negro o blanco: nada de grises."""
    def __init__(self):
        self.im = Image.new("L", (W, H), 255)
        self.d = ImageDraw.Draw(self.im)
        self.d.fontmode = "L"
    def text(self, xy, s, font, anchor="ls", tracking=0, claro=False):
        self.d.fontmode = "1" if (claro or getattr(self, "sin_suavizado", False)) else "L"   # blanco sobre negro: sin suavizado
        fill = 255 if claro else 0
        if tracking:
            x, y = xy
            total = sum(self.d.textlength(ch, font=font) for ch in s) + tracking * (len(s) - 1)
            if anchor[0] == "r": x -= total
            elif anchor[0] == "m": x -= total / 2
            for ch in s:
                self.d.text((x, y), ch, font=font, fill=fill, anchor="l" + anchor[1]); x += self.d.textlength(ch, font=font) + tracking
            return total
        self.d.text(xy, s, font=font, fill=fill, anchor=anchor)
        return self.d.textlength(s, font=font)
    def w(self, s, font): return self.d.textlength(s, font=font)
    def hline(self, x0, x1, y, grosor=1, punteado=False):
        if punteado:
            for x in range(int(x0), int(x1), 3): self.d.point((x, y), fill=0)
        else: self.d.rectangle([x0, y, x1, y + grosor - 1], fill=0)
    def vline(self, x, y0, y1, punteado=False):
        if punteado:
            for y in range(int(y0), int(y1), 3): self.d.point((x, y), fill=0)
        else: self.d.rectangle([x, y0, x, y1], fill=0)
    def tri(self, x, y, size, arriba, claro=False):
        h = size; w = size + (size % 2 == 0); f = 255 if claro else 0
        pts = [(x, y + h), (x + w - 1, y + h), (x + (w - 1) / 2, y)] if arriba else [(x, y), (x + w - 1, y), (x + (w - 1) / 2, y + h)]
        self.d.polygon(pts, fill=f); return w
    def reloj(self, cx, cy, r=5, claro=False):
        """Relojito de 'dato con demora'."""
        f = 255 if claro else 0
        self.d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=f, width=1)
        self.d.line([(cx, cy), (cx, cy - r + 2)], fill=f); self.d.line([(cx, cy), (cx + r - 3, cy + 1)], fill=f)
    def spark(self, box, serie, grosor=2, trama=False, punto=True, base=None):
        x0, y0, x1, y1 = box
        s = [v for v in (serie or []) if v is not None]
        if len(s) < 2:
            self.hline(x0, x1, (y0 + y1) // 2, punteado=True); return          # sin historial: línea de puntos
        lo, hi = min(s), max(s)
        if base is not None: lo, hi = min(lo, base), max(hi, base)
        if hi - lo < 1e-12: hi = lo + 1
        n = len(s)
        pts = [(round(x0 + (x1 - x0) * i / (n - 1)), round(y1 - (y1 - y0) * (v - lo) / (hi - lo))) for i, v in enumerate(s)]
        if trama:      # relleno con puntitos (se ve como un gris suave sin usar grises)
            ys = {}
            for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
                for x in range(xa, xb + 1):
                    ys[x] = round(ya + (yb - ya) * ((x - xa) / max(1, xb - xa)))
            for x, yt in ys.items():
                for y in range(yt + grosor, y1 + 1):
                    if x % 2 == 0 and y % 2 == 0: self.d.point((x, y), fill=0)
        if base is not None:
            yb = round(y1 - (y1 - y0) * (base - lo) / (hi - lo)); self.hline(x0, x1, yb, punteado=True)
        self.d.line(pts, fill=0, width=grosor, joint="curve")
        if punto:
            px, py = pts[-1]; r = grosor + 1
            self.d.ellipse([px - r, py - r, px + r, py + r], fill=0)
    def pill(self, box, radio, lleno):
        if lleno: self.d.rounded_rectangle(box, radio, fill=0)
        else: self.d.rounded_rectangle(box, radio, outline=0, width=2)

def _min_stale(a): return bool(a.get("stale")) and a.get("precio") is not None

def _min_precio(a, dolar=False):
    if a.get("precio") is None: return "—"
    return ("$ " if dolar else moneda_pre(a)) + precio(a)

def _min_dolar(a): return a.get("id") in ("MEP", "CCL", "OFI")

# ---- MEDIO B: cinco columnas iguales, centradas, mismo margen a izquierda y derecha
MB_M, MB_C, MB_G = 16, 144, 12
MB_COLS = tuple(MB_M + i * (MB_C + MB_G) for i in range(5))
MB_ANCHO = MB_C

def _mb_etiqueta_top(a, i):
    return a["nombre"].upper() if i < 2 else {"MEP": "MEP", "CCL": "CCL", "BTC": "BTC"}[a["id"]]

def _mb_nombre_pie(a):
    return {"SPX": "S&P 500", "NDX": "NASDAQ", "BTC": "BTC"}.get(a["id"], a["id"])

def _mb_punteada(lz, x0, x1, y):
    """Línea punteada de 1 px: 2 px negro, 2 px blanco."""
    x = int(x0)
    while x <= int(x1):
        lz.d.rectangle([x, y, min(x + 1, int(x1)), y], fill=0)
        x += 4

def _mb_trazo(lz, pts, grosor=2):
    """Trazo de píxeles enteros, sin suavizado."""
    def plot(x, y):
        for k in range(grosor):
            lz.d.point((x, y + k), fill=0)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx - dy
        while True:
            plot(x0, y0)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

def _mb_disco(lz, cx, cy, r=2):
    cx, cy, r = int(round(cx)), int(round(cy)), int(r)
    for y in range(-r, r + 1):
        for x in range(-r, r + 1):
            if x * x + y * y <= r * r + r:
                lz.d.point((cx + x, cy + y), fill=0)

def _mb_spark(lz, box, serie, faltante=False):
    """30 días, trazo de 2 px y línea punteada en el primer precio del período."""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    s = [v for v in (serie or []) if v is not None]
    if faltante or len(s) < 2:
        _mb_punteada(lz, x0, x1, int(round((y0 + y1) / 2))); return
    pad = 4
    xa, ya, xb, yb = x0 + pad, y0 + pad, x1 - pad, y1 - pad
    lo, hi = min(s), max(s)
    if hi - lo < 1e-12: hi = lo + 1
    def yy(v): return int(round(yb - (yb - ya) * (v - lo) / (hi - lo)))
    n = len(s)
    pts = [(int(round(xa + (xb - xa) * i / (n - 1))), yy(v)) for i, v in enumerate(s)]
    _mb_punteada(lz, xa, xb, yy(s[0]))
    _mb_trazo(lz, pts, 2)
    _mb_disco(lz, pts[-1][0], pts[-1][1], 2)

def _mb_reloj(lz, x_fin_texto, y_centro):
    """Reloj de 12 px (círculo de 1 px con dos agujas), 8 px a la derecha del texto."""
    lz.reloj(x_fin_texto + 8 + 6, y_centro, 6)

def _mb_pct(lz, x, y, a, font, anchor):
    """▲ o ▼ y el valor. Desde 3% (suba o baja), pastilla negra con texto blanco."""
    if a.get("precio") is None: return
    v = a.get("var_pct")
    if v is None:
        lz.text((int(x), int(y)), "—", font, anchor); return
    num = miles(abs(v), 2) + "%"
    flecha = "▲" if v > 0 else ("▼" if v < 0 else "")
    if abs(v) < 0.005: flecha = ""
    gap = 3 if flecha else 0
    fw = lz.w(flecha, font) if flecha else 0
    total = fw + gap + lz.w(num, font)
    fuerte = abs(v) >= 3
    pad = 3 if fuerte else 0
    x = int(round(x)); y = int(round(y))
    left = x - int(round(total)) if anchor.startswith("r") else x
    if fuerte:
        lz.d.rectangle([left - pad, y - 2, left + int(round(total)) + pad - 1, y + font.size + 2], fill=0)
    cx = left
    if flecha:
        lz.text((cx, y), flecha, font, "lt", claro=fuerte)
        cx += fw + gap
    lz.text((cx, y), num, font, "lt", claro=fuerte)

def estilo_tablero_medio_b(data):
    lz = Lienzo(); lz.sin_suavizado = True
    M = MB_M
    der = W - M - 1
    top = [buscar(data, "indices", "SPX"), buscar(data, "indices", "NDX"), buscar(data, "indices", "BTC"),
           buscar(data, "fx", "MEP"), buscar(data, "fx", "CCL")]
    # Divisorias en el medio del hueco, a ambos lados de BTC. MEP y CCL quedan juntos.
    lz.vline(MB_COLS[1] + MB_C + MB_G // 2, 16, 165)
    lz.vline(MB_COLS[2] + MB_C + MB_G // 2, 16, 165)
    f_lbl = F("Inter-SemiBold", 13)
    f_top_px = F("InterDisplay-SemiBold", 30)
    f_top_pct = F("Inter-Medium", 16)
    for i, a in enumerate(top):
        x = MB_COLS[i]
        wl = lz.text((x, 16), _mb_etiqueta_top(a, i), f_lbl, "lt", tracking=1.0)
        if _min_stale(a): _mb_reloj(lz, x + wl, 22)
        lz.text((x, 36), _min_precio(a, _min_dolar(a)), f_top_px, "lt")
        _mb_pct(lz, x, 74, a, f_top_pct, "lt")
        _mb_spark(lz, (x, 100, x + MB_C - 1, 160), a.get("serie"), faltante=a.get("precio") is None)
    lz.hline(M, der, 172, grosor=2)
    # Dos filas de cinco. El campo grupo no se dibuja.
    acc = data.get("acciones", [])[:10]
    f_id, f_acc_pct, f_acc_px = F("Inter-SemiBold", 15), F("Inter-Medium", 14), F("InterDisplay-SemiBold", 26)
    for i, a in enumerate(acc):
        r, c = divmod(i, 5)
        x = MB_COLS[c]; y = (188, 328)[min(r, 1)]
        wl = lz.text((x, y), a["id"], f_id, "lt", tracking=0.4)
        if _min_stale(a): _mb_reloj(lz, x + wl, y + 6)
        _mb_pct(lz, x + MB_C - 1, y, a, f_acc_pct, "rt")
        lz.text((x, y + 22), _min_precio(a), f_acc_px, "lt")
        _mb_spark(lz, (x, y + 54, x + MB_C - 1, y + 108), a.get("serie"), faltante=a.get("precio") is None)
    # --- pie: leyenda de plazos a la izquierda, misma línea que la fecha y hora.
    # Un aviso de estado ("Sin conexión" / "Con retraso") la reemplaza: nunca se superponen.
    f_pie = F("Inter-Medium", 12)
    n = ahora_data(data)
    lz.text((der, 460), f"{n:%d/%m} · {n:%H:%M}", f_pie, "rt")
    visibles = ["SPX", "NDX", "MEP", "CCL", "BTC"] + [a["id"] for a in acc]
    orden = {k: j for j, k in enumerate(visibles)}
    viejos_v = [a for a in viejos(data) if a.get("id") in orden and a.get("precio") is not None]
    viejos_v.sort(key=lambda a: orden[a["id"]])
    mostrados = top + acc
    sin_conexion = bool(mostrados) and all(a.get("stale") or a.get("precio") is None for a in mostrados)
    if sin_conexion:
        pie_izq = "Sin conexión"
    elif len(viejos_v) > 5:
        pie_izq = f"Con retraso: {len(viejos_v)} datos"
    elif viejos_v:
        pie_izq = "Con retraso: " + ", ".join(_mb_nombre_pie(a) for a in viejos_v)
    else:
        pie_izq = "Gráficos: 30 ruedas · BTC: 30 días"
    lz.text((M, 460), pie_izq, f_pie, "lt")
    return lz.im

# Bolita de batería: 15 px de diámetro, centrada en x=400, arriba en y=458
# (alineada con el texto del pie). Sin contorno: lo vacío queda blanco.
# Bitmaps 15×15 sacados de la referencia aprobada (1 bit, sin suavizado).
BAT_LEFT, BAT_TOP, BAT_CX = 393, 458, 400
BATERIAS = {
    "bat4": (  # ≥75%: disco completo (4/4)
        ".....#####.....",
        "...#########...",
        "..###########..",
        ".#############.",
        ".#############.",
        "###############",
        "###############",
        "###############",
        "###############",
        "###############",
        ".#############.",
        ".#############.",
        "..###########..",
        "...#########...",
        ".....#####.....",
    ),
    "bat3": (  # 50–74%: 3/4, falta el cuarto superior izquierdo
        ".......###.....",
        ".......#####...",
        ".......######..",
        ".......#######.",
        ".......#######.",
        ".......########",
        ".......########",
        ".......########",
        "###############",
        "###############",
        ".#############.",
        ".#############.",
        "..###########..",
        "...#########...",
        ".....#####.....",
    ),
    "bat2": (  # 25–49%: semicírculo derecho (2/4)
        ".......###.....",
        ".......#####...",
        ".......######..",
        ".......#######.",
        ".......#######.",
        ".......########",
        ".......########",
        ".......########",
        ".......########",
        ".......########",
        ".......#######.",
        ".......#######.",
        ".......######..",
        ".......#####...",
        ".......###.....",
    ),
    "bat1": (  # <25%: cuarto superior derecho (1/4)
        ".......###.....",
        ".......#####...",
        ".......######..",
        ".......#######.",
        ".......#######.",
        ".......########",
        ".......########",
        ".......########",
        "...............",
        "...............",
        "...............",
        "...............",
        "...............",
        "...............",
        "...............",
    ),
    "charge": (  # rayo 8×15, centrado en el mismo lugar
        ".........##....",
        "........###....",
        ".......###.....",
        "......###......",
        ".....###.......",
        "....###........",
        "....#######....",
        "...#######.....",
        ".......###.....",
        "......###......",
        "......##.......",
        ".....##........",
        "....##.........",
        "....#..........",
        "...##..........",
    ),
}
VARIANTES_BATERIA = tuple(BATERIAS)


def estampar_bateria(im, variante):
    """Copia la imagen y pinta el indicador. variante None deja la base sin símbolo."""
    out = im.copy()
    if not variante:
        return out
    filas = BATERIAS[variante]
    px = out.load()
    for dy, fila in enumerate(filas):
        for dx, ch in enumerate(fila):
            if ch == "#":
                px[BAT_LEFT + dx, BAT_TOP + dy] = 0
    return out


def a_1bit(im):
    return im.point(lambda p: 255 if p >= UMBRAL else 0).convert("L")

def png_1bit(path, im):
    """PNG escala de grises de 1 bit (color type 0), sin dependencias extra."""
    px = im.load(); rows = []
    for y in range(H):
        row = bytearray([0]); acc = 0; n = 0
        for x in range(W):
            acc = (acc << 1) | (1 if px[x, y] >= 128 else 0); n += 1
            if n == 8: row.append(acc); acc = 0; n = 0
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 1, 0, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")
    with open(path, "wb") as f: f.write(data)
    return len(data)

def dibujar(data):
    """Imagen final en modo L, solo 0 y 255. Si falla el dibujo, una pantalla de error."""
    try:
        return a_1bit(estilo_tablero_medio_b(data))
    except Exception as e:
        lz = Lienzo()
        lz.text((40, 120), "No se pudo dibujar la pantalla.", F("Inter-Medium", 18))
        lz.text((40, 150), str(e)[:70], F("Inter-Regular", 13))
        return a_1bit(lz.im)

def png_a_archivo(path, data, variante=None):
    im = dibujar(data)
    if variante:
        im = estampar_bateria(im, variante)
    return png_1bit(path, im), im


def png_variantes(dir_screens, nombre, data):
    """Dibuja una sola vez y escribe la base más las 5 variantes de batería.

    nombre: tablero_medio_b-AAAAMMDD-HHMMSS.png
    variantes: tablero_medio_b-AAAAMMDD-HHMMSS_bat4.png (etc.)
    """
    im = dibujar(data)
    base = os.path.join(dir_screens, nombre)
    escritos = {None: (base, png_1bit(base, im), im)}
    raiz, ext = os.path.splitext(nombre)
    for var in VARIANTES_BATERIA:
        ruta = os.path.join(dir_screens, f"{raiz}_{var}{ext}")
        stamped = estampar_bateria(im, var)
        escritos[var] = (ruta, png_1bit(ruta, stamped), stamped)
    return escritos
