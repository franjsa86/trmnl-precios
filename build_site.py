#!/usr/bin/env python3
"""Arma el sitio estático que el TRMNL lee como si fuera su servidor.

El firmware (FW 1.5.12, y el mismo pedido en el fuente de referencia) hace
GET <base>/api/setup y GET <base>/api/display, sin barra final.
/api/setup solo acepta HTTP 200: no sigue un 301/302. Por eso los JSON van
en archivos sin extensión (api/setup y api/display) y no en un directorio
con index.html: GitHub Pages redirige /api/setup -> /api/setup/ con 301.
El cuerpo se parsea como JSON sin mirar el Content-Type. La imagen se
reconoce por los primeros bytes (PNG), no por el tipo MIME, y tiene que
ser una URL https absoluta. El equipo la vuelve a bajar solo si cambia filename.
Además de la PNG base se escriben cinco variantes con batería (_bat4/_bat3/_bat2/_bat1/_charge).
El JSON de Pages sigue apuntando a la imagen base, sin indicador.

  python3 build_site.py --base-url https://USUARIO.github.io/REPO --data data.json --site sitio
"""
import argparse, datetime as dt, json, os, shutil, struct, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import render  # noqa: E402

MAX_BYTES = 90000  # tope del firmware sin PSRAM (DIY Kit)


def _zona():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("America/Argentina/Buenos_Aires")
    except Exception:
        return dt.timezone(dt.timedelta(hours=-3))


def refresh_segundos(cfg):
    """Siempre 15 minutos. El equipo no distingue rueda de noche."""
    return int((cfg.get("rueda") or {}).get("refresh_seg", 900))


def _png_valido(path):
    """Firma PNG, 800x480, escala de grises de 1 bit (color type 0, bit depth 1)."""
    with open(path, "rb") as f:
        blob = f.read(33)
    if blob[:8] != b"\x89PNG\r\n\x1a\n":
        return False, "no es PNG"
    if blob[12:16] != b"IHDR":
        return False, "sin IHDR"
    w, h, depth, color = struct.unpack(">IIBB", blob[16:26])
    if (w, h, depth, color) != (800, 480, 1, 0):
        return False, f"IHDR {w}x{h} depth={depth} color={color}"
    return True, "ok"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-url", default=os.environ.get("PAGES_URL", ""))
    ap.add_argument("--data", default=os.path.join(AQUI, "data.json"))
    ap.add_argument("--config", default=os.path.join(AQUI, "config.json"))
    ap.add_argument("--site", default=os.path.join(AQUI, "sitio"))
    a = ap.parse_args(argv)
    if not a.base_url:
        sys.exit("Falta --base-url (o PAGES_URL), por ejemplo https://franjsa86.github.io/trmnl-precios")
    base = a.base_url.rstrip("/")
    cfg = json.load(open(a.config, encoding="utf-8"))
    data = json.load(open(a.data, encoding="utf-8"))

    ahora = dt.datetime.now(_zona())
    # segundos en el nombre: cada corrida es un archivo nuevo y el equipo la baja
    nombre = f"tablero_medio_b-{ahora:%Y%m%d-%H%M%S}.png"
    if os.path.isdir(a.site):
        shutil.rmtree(a.site)
    os.makedirs(os.path.join(a.site, "api"))
    os.makedirs(os.path.join(a.site, "screens"))

    escritos = render.png_variantes(os.path.join(a.site, "screens"), nombre, data)
    ruta, peso, _im = escritos[None]
    for var, (ruta_v, peso_v, _im_v) in escritos.items():
        ok, motivo = _png_valido(ruta_v)
        if not ok:
            sys.exit(f"PNG inválido ({var or 'base'}): {motivo}")
        if peso_v > MAX_BYTES:
            sys.exit(f"La imagen {os.path.basename(ruta_v)} pesa {peso_v} bytes; el firmware sin PSRAM acepta hasta {MAX_BYTES}.")
    url_img = f"{base}/screens/{nombre}"
    if not url_img.startswith("https://"):
        sys.exit(f"image_url tiene que ser https absoluta, quedó {url_img}")

    rate = refresh_segundos(cfg)
    setup = {"status": 200, "api_key": "precios", "friendly_id": "PRECIOS",
             "image_url": url_img, "message": "Pantalla de precios lista"}
    display = {"status": 0, "image_url": url_img, "filename": nombre, "refresh_rate": rate,
               "image_url_timeout": 0, "update_firmware": False, "firmware_url": "", "reset_firmware": False}
    for fn, obj in (("setup", setup), ("display", display)):
        with open(os.path.join(a.site, "api", fn), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    open(os.path.join(a.site, ".nojekyll"), "w").close()
    faltan = (data.get("resumen") or {}).get("sin_datos") or []
    viejos = (data.get("resumen") or {}).get("stale") or []
    with open(os.path.join(a.site, "index.html"), "w", encoding="utf-8") as f:
        f.write(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Precios TRMNL</title>
<style>body{{font:15px system-ui,sans-serif;margin:1.5rem;background:#e9e9e9;color:#111}}
img{{border:14px solid #222;border-radius:8px;image-rendering:pixelated;max-width:100%;height:auto;background:#fff}}</style>
<h1>Precios</h1>
<p>Generado {ahora:%d/%m/%Y %H:%M} ART · tablero_medio_b · PNG 1 bit · el equipo vuelve en {rate // 60} min</p>
<img src="screens/{nombre}" width="800" height="480" alt="pantalla de precios">
<p><a href="api/display">api/display</a> · <a href="api/setup">api/setup</a></p>
<p>Variantes de batería (las elige el Worker según el voltaje del equipo):
<a href="screens/{nombre[:-4]}_bat4.png">bat4</a> ·
<a href="screens/{nombre[:-4]}_bat3.png">bat3</a> ·
<a href="screens/{nombre[:-4]}_bat2.png">bat2</a> ·
<a href="screens/{nombre[:-4]}_bat1.png">bat1</a> ·
<a href="screens/{nombre[:-4]}_charge.png">charge</a></p>
""")
    vars_txt = ", ".join(f"{v}={escritos[v][1]}b" for v in render.VARIANTES_BATERIA)
    print(f"ok {nombre} ({peso} bytes) refresh {rate}s; viejos={viejos or 'ninguno'}; sin_datos={faltan or 'ninguno'}")
    print(f"variantes {vars_txt}")
    print(f"image_url {url_img}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
