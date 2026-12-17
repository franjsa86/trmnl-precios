#!/usr/bin/env python3
"""Baja precios de APIs públicas gratuitas (sin clave) y escribe data.json. Sin IA, sin cuentas, sin acceso a IBKR.

Cada activo tiene una cadena de fuentes (primaria -> respaldos). Se prueba en orden hasta conseguir un dato
FRESCO; si ninguna lo da, se usa el mejor dato disponible o el último dato bueno guardado en cache.json,
siempre marcado stale=true. Si no hay nada, precio=null y la pantalla muestra "—". Nunca lanza excepciones hacia afuera.

Fuentes (todas sin API key; ver PLAN_SERVIDOR.md para límites y términos):
  acciones/índices : CNBC quote+charts (primaria) -> Nasdaq api.nasdaq.com (EE.UU.) -> Yahoo chart (no verificada desde el box)
  Bitcoin          : Binance -> CoinGecko -> CNBC BTC.CM=
  dólar MEP/CCL/of.: DolarAPI -> ArgentinaDatos (último dato) -> CriptoYa
  EUR/USD          : CNBC EUR= -> Frankfurter (BCE, un dato por día)

Uso: python fetch_data.py [--config config.json] [--out data.json] [--cache cache.json] [--solo MELI,BTC] [--todos]
"""
import argparse, datetime as dt, json, math, os, re, sys, time, urllib.parse, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
UTC = dt.timezone.utc
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


# ------------------------------------------------------------------ zonas horarias (sin depender de tzdata)
def _dom(y, m, wd, n):
    """n-ésimo día de la semana wd (0=lun) del mes; n=-1: el último."""
    if n > 0:
        d = dt.date(y, m, 1)
        d += dt.timedelta(days=(wd - d.weekday()) % 7 + 7 * (n - 1))
        return d.day
    d = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
    return (d - dt.timedelta(days=(d.weekday() - wd) % 7)).day


class ZonaRegla(dt.tzinfo):
    """Respaldo si no hay base de zonas horarias (Windows sin el paquete tzdata). Reglas de EE.UU. y UE."""
    def __init__(self, std_h, regla=None, nombre="X"):
        self.std, self.regla, self.nombre = dt.timedelta(hours=std_h), regla, nombre
    def _dst(self, n):
        y = n.year
        if self.regla == "us":
            return dt.datetime(y, 3, _dom(y, 3, 6, 2), 2) <= n < dt.datetime(y, 11, _dom(y, 11, 6, 1), 2)
        if self.regla == "eu":
            return dt.datetime(y, 3, _dom(y, 3, 6, -1), 2) <= n < dt.datetime(y, 10, _dom(y, 10, 6, -1), 3)
        return False
    def utcoffset(self, d): return self.std + (dt.timedelta(hours=1) if d is not None and self._dst(d.replace(tzinfo=None)) else dt.timedelta(0))
    def dst(self, d): return dt.timedelta(hours=1) if d is not None and self._dst(d.replace(tzinfo=None)) else dt.timedelta(0)
    def tzname(self, d): return self.nombre


def zona(nombre):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(nombre)
    except Exception:
        return {"America/New_York": ZonaRegla(-5, "us", "ET"), "Europe/Paris": ZonaRegla(1, "eu", "CET"),
                "America/Argentina/Buenos_Aires": ZonaRegla(-3, None, "ART")}.get(nombre, UTC)


MERCADOS = {  # abre/cierra en hora local del mercado; lun-vie salvo feriados de config.json
    "US": {"tz": "America/New_York", "abre": (9, 30), "cierra": (16, 0), "demora": True},
    "EU": {"tz": "Europe/Paris", "abre": (9, 0), "cierra": (17, 30), "demora": True},
    "AR": {"tz": "America/Argentina/Buenos_Aires", "abre": (10, 0), "cierra": (17, 0), "demora": False},
    "FX": {"tz": "America/Argentina/Buenos_Aires", "abre": (0, 0), "cierra": (23, 59), "demora": False},   # EUR/USD: lun-vie casi 24 h
    "CRIPTO": {"tz": "UTC", "abre": (0, 0), "cierra": (23, 59), "demora": False},
}
UMBRALES_DEFAULT = {"acciones_rueda_min": 30, "demora_fuente_min": 15, "fx_ar_min": 120, "divisa_min": 120,
                    "cripto_min": 30, "gracia_sesiones": 0, "cache_max_horas": 168}
CLASE_UMBRAL = {"accion": "acciones_rueda_min", "indice": "acciones_rueda_min", "fx_ar": "fx_ar_min",
                "divisa": "divisa_min", "cripto": "cripto_min"}


def a_local(mercado, t_utc):
    return t_utc.astimezone(zona(MERCADOS[mercado]["tz"]))


def es_habil(mercado, fecha, feriados):
    if mercado == "CRIPTO": return True
    return fecha.weekday() < 5 and fecha.isoformat() not in set((feriados or {}).get(mercado, []))


def abierto(mercado, ahora, feriados=None):
    if mercado == "CRIPTO": return True
    loc = a_local(mercado, ahora)
    if not es_habil(mercado, loc.date(), feriados): return False
    m = MERCADOS[mercado]
    mins = loc.hour * 60 + loc.minute
    return m["abre"][0] * 60 + m["abre"][1] <= mins < m["cierra"][0] * 60 + m["cierra"][1]


def dia_habil_antes(mercado, fecha, n, feriados):
    """Retrocede n días hábiles desde fecha (n=0 devuelve fecha)."""
    while n > 0:
        fecha -= dt.timedelta(days=1)
        if es_habil(mercado, fecha, feriados): n -= 1
    return fecha


def ultima_sesion(mercado, ahora, feriados=None):
    """Fecha de la última sesión ya terminada (si hoy es hábil y ya cerró, hoy; si no, el día hábil anterior)."""
    loc = a_local(mercado, ahora)
    hoy = loc.date()
    m = MERCADOS[mercado]
    if es_habil(mercado, hoy, feriados) and loc.hour * 60 + loc.minute >= m["cierra"][0] * 60 + m["cierra"][1]:
        return hoy
    return dia_habil_antes(mercado, hoy, 1, feriados)


def cierre_de(mercado, fecha):
    """datetime UTC del cierre de 'fecha' en el mercado (para fuentes que solo dan la fecha)."""
    m = MERCADOS[mercado]
    return dt.datetime(fecha.year, fecha.month, fecha.day, m["cierra"][0], m["cierra"][1], tzinfo=zona(m["tz"])).astimezone(UTC)


def evaluar(clase, mercado, as_of, intradia, ahora, umbrales=None, feriados=None):
    """-> (stale: bool, motivo: str|None). Se evalúa en el momento de armar la pantalla."""
    u = {**UMBRALES_DEFAULT, **(umbrales or {})}
    if as_of is None: return True, "la fuente no informa la hora del dato"
    edad = max(0.0, (ahora - as_of).total_seconds() / 60)
    if mercado == "CRIPTO":
        lim = u["cripto_min"]
        return (edad > lim, f"dato de hace {edad:.0f} min (límite {lim})" if edad > lim else None)
    if intradia and abierto(mercado, ahora, feriados):
        lim = u[CLASE_UMBRAL[clase]] + (u["demora_fuente_min"] if MERCADOS[mercado]["demora"] else 0)
        return (edad > lim, f"dato de hace {edad:.0f} min en rueda (límite {lim})" if edad > lim else None)
    esperada = dia_habil_antes(mercado, ultima_sesion(mercado, ahora, feriados), int(u["gracia_sesiones"]), feriados)
    f = a_local(mercado, as_of).date()
    if f < esperada:
        return True, f"último dato del {f.isoformat()}; se esperaba al menos el del {esperada.isoformat()}"
    return False, None


# ------------------------------------------------------------------ red
class Sesion:
    """Pide JSON con reintentos cortos y recuerda las respuestas de esta corrida (una sola llamada por URL)."""
    def __init__(self, timeout=15, tries=2, pausa=0.15, presupuesto_s=150):
        self.memo, self.timeout, self.tries, self.pausa = {}, timeout, tries, pausa
        self.t0, self.presupuesto, self.caidos = time.monotonic(), presupuesto_s, {}   # caidos: host -> fallos de red seguidos
    def json(self, url, headers=None):
        if url in self.memo:
            v = self.memo[url]
            if isinstance(v, Exception): raise v
            return v
        host = urllib.parse.urlsplit(url).netloc
        if time.monotonic() - self.t0 > self.presupuesto: raise RuntimeError("se agotó el tiempo máximo de esta corrida")
        if self.caidos.get(host, 0) >= 3: raise RuntimeError(f"{host} no responde (se omite en esta corrida)")   # sin internet: no esperar 100 veces
        err = None
        for i in range(self.tries):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    v = json.loads(r.read().decode("utf-8"))
                self.memo[url] = v; self.caidos[host] = 0; time.sleep(self.pausa)
                return v
            except Exception as e:
                err = e
                if not hasattr(e, "code"): self.caidos[host] = self.caidos.get(host, 0) + 1
                if getattr(e, "code", 0) in (400, 401, 403, 404, 429): break    # reintentar no ayuda
                time.sleep(1.0 * (i + 1))
        err = RuntimeError(f"{url.split('?')[0]}: {err}")
        self.memo[url] = err
        raise err


def fnum(s):
    if s is None: return None
    if isinstance(s, (int, float)): return float(s)
    s = str(s).replace(",", "").replace("$", "").replace("%", "").replace("€", "").strip()
    try: return float(s)
    except ValueError: return None


def iso(t): return t.astimezone(UTC).isoformat(timespec="seconds") if t else None
def parse_iso(s):
    if not s: return None
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=UTC)
    except ValueError: return None


# ------------------------------------------------------------------ series (listas de cierres diarios)
def _unir_serie(barras, fecha_q, last, n):
    """barras: [(AAAAMMDD, cierre)], fecha_q: AAAAMMDD de la cotización. Deja la serie terminando en el precio actual."""
    s = list(barras)
    if s and fecha_q and s[-1][0] == fecha_q: s[-1] = (fecha_q, last)
    elif fecha_q and (not s or s[-1][0] < fecha_q): s.append((fecha_q, last))
    return [round(c, 6) for _, c in s[-n:]]


# ------------------------------------------------------------------ fuentes: acciones e índices
CNBC_Q = "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols={}&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json"


def cnbc_cotizaciones(ses, simbolos):
    q = urllib.parse.quote("|".join(simbolos), safe="")
    d = ses.json(CNBC_Q.format(q))
    return {x.get("symbol"): x for x in d["FormattedQuoteResult"]["FormattedQuote"] if x.get("code") in (0, "0", None)}


def cnbc_barras(ses, sym):
    # el nombre "1M" es engañoso: devuelve ~1 año de velas diarias
    d = ses.json("https://ts-api.cnbc.com/harmony/app/charts/1M.json?symbol=" + urllib.parse.quote(sym, safe=""))
    return [(b["tradeTime"][:8], float(b["close"])) for b in d["barData"]["priceBars"] if b.get("close") not in (None, "")]


def fuente_cnbc(ses, it, mercado, ndias, ahora):
    sym = it["cnbc"]
    q = ses.memo.get("_q", {}).get(sym) or cnbc_cotizaciones(ses, [sym]).get(sym)
    if not q: raise ValueError("CNBC no devolvió la cotización")
    last = fnum(q.get("last"))
    if not last: raise ValueError("cotización sin precio")
    lt = q.get("last_time") or ""
    chg = fnum(q.get("change"))
    if "T" in lt:
        as_of = dt.datetime.strptime(lt, "%Y-%m-%dT%H:%M:%S.%f%z").astimezone(UTC); intradia = True
        prev = fnum(q.get("previous_day_closing")); fq = lt[:10].replace("-", "")
    else:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", lt): raise ValueError("cotización sin fecha")
        f = dt.date.fromisoformat(lt); as_of = cierre_de(mercado, f); intradia = False; fq = lt.replace("-", "")
        prev = round(last - chg, 6) if chg is not None else None     # tras el cierre CNBC repite el último precio como "cierre previo"
    if prev is None and chg is not None: prev = round(last - chg, 6)
    serie = []
    try: serie = _unir_serie(cnbc_barras(ses, sym), fq, last, ndias)
    except Exception: pass                        # sin velas: la serie sale de la cache
    return {"precio": last, "previo": prev, "as_of": as_of, "intradia": intradia, "serie": serie, "moneda": q.get("currencyCode")}


_MES = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


def _ts_nasdaq(texto, mercado="US"):
    m = re.search(r"([A-Z][a-z]{2}) (\d{1,2}), (\d{4})(?: (\d{1,2}):(\d{2}) (AM|PM))?", texto or "")
    if not m: return None, False
    mes, d, y = _MES[m.group(1)], int(m.group(2)), int(m.group(3))
    if m.group(4):
        h = int(m.group(4)) % 12 + (12 if m.group(6) == "PM" else 0)
        return dt.datetime(y, mes, d, h, int(m.group(5)), tzinfo=zona("America/New_York")).astimezone(UTC), True
    return cierre_de(mercado, dt.date(y, mes, d)), False


def fuente_nasdaq(ses, it, mercado, ndias, ahora):
    if mercado != "US" or not it.get("nasdaq"): raise ValueError("no aplica (solo EE.UU.)")
    sym, clase = it["nasdaq"], it.get("nasdaq_clase", "stocks")
    d = ses.json(f"https://api.nasdaq.com/api/quote/{sym}/info?assetclass={clase}", {"Accept": "application/json"})["data"]
    if not d: raise ValueError("Nasdaq no conoce el símbolo")
    p, s = d.get("primaryData") or {}, d.get("secondaryData") or {}
    cierre = s if (s.get("lastSalePrice") and "Closed" in (s.get("lastTradeTimestamp") or "")) else None
    x = cierre or p      # con pre/post mercado, primaryData es la extendida: la rueda regular está en secondaryData
    price, chg = fnum(x.get("lastSalePrice")), fnum(x.get("netChange"))
    if not price: raise ValueError("sin precio")
    as_of, intr = _ts_nasdaq(x.get("lastTradeTimestamp"), mercado)
    if cierre: intr = False
    prev = round(price - chg, 6) if chg is not None else None
    serie = []
    try:
        hoy = ahora.date()
        h = ses.json(f"https://api.nasdaq.com/api/quote/{sym}/historical?assetclass={clase}&fromdate={(hoy - dt.timedelta(days=60)).isoformat()}&limit=60")
        filas = h["data"]["tradesTable"]["rows"]
        barras = sorted((dt.datetime.strptime(r["date"], "%m/%d/%Y").strftime("%Y%m%d"), fnum(r["close"])) for r in filas if fnum(r.get("close")))
        fq = a_local("US", as_of).strftime("%Y%m%d") if as_of else ""
        serie = _unir_serie(barras, fq, price, ndias)
    except Exception: pass
    return {"precio": price, "previo": prev, "as_of": as_of, "intradia": intr, "serie": serie, "moneda": "USD"}


def fuente_yahoo(ses, it, mercado, ndias, ahora):
    sym = it.get("yahoo") or (it["id"] if mercado == "US" else None)
    if not sym: raise ValueError("sin símbolo de Yahoo")
    d = ses.json(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=2mo&interval=1d")
    r = d["chart"]["result"][0]; meta = r["meta"]
    price = fnum(meta.get("regularMarketPrice")); t = meta.get("regularMarketTime")
    if not price or not t: raise ValueError("respuesta sin precio u hora")
    as_of = dt.datetime.fromtimestamp(t, UTC)
    tz = zona(MERCADOS[mercado]["tz"])
    barras = [(dt.datetime.fromtimestamp(ts, UTC).astimezone(tz).strftime("%Y%m%d"), c)
              for ts, c in zip(r.get("timestamp") or [], (r["indicators"]["quote"][0].get("close") or [])) if c is not None]
    fq = as_of.astimezone(tz).strftime("%Y%m%d")
    serie = _unir_serie(barras, fq, price, ndias)
    prev = serie[-2] if len(serie) >= 2 else fnum(meta.get("chartPreviousClose"))
    return {"precio": price, "previo": prev, "as_of": as_of, "intradia": True, "serie": serie, "moneda": meta.get("currency")}


# ------------------------------------------------------------------ fuentes: cripto
def fuente_binance(ses, it, mercado, ndias, ahora):
    par = it.get("binance", "BTCUSDT")
    d = ses.json(f"https://api.binance.com/api/v3/ticker/24hr?symbol={par}")
    price, op = fnum(d["lastPrice"]), fnum(d["openPrice"])
    if not price: raise ValueError("sin precio")
    serie = []
    try:
        k = ses.json(f"https://api.binance.com/api/v3/klines?symbol={par}&interval=1d&limit={ndias + 1}")
        serie = [round(float(x[4]), 6) for x in k][-ndias:]
        if serie: serie[-1] = price
    except Exception: pass
    return {"precio": price, "previo": op, "as_of": dt.datetime.fromtimestamp(d["closeTime"] / 1000, UTC), "intradia": True, "serie": serie, "moneda": "USD"}


def fuente_coingecko(ses, it, mercado, ndias, ahora):
    cid = it.get("coingecko", "bitcoin")
    d = ses.json(f"https://api.coingecko.com/api/v3/simple/price?ids={cid}&vs_currencies=usd&include_24hr_change=true&include_last_updated_at=true")[cid]
    price, ch = fnum(d["usd"]), fnum(d.get("usd_24h_change"))
    if not price: raise ValueError("sin precio")
    serie = []
    try:
        h = ses.json(f"https://api.coingecko.com/api/v3/coins/{cid}/market_chart?vs_currency=usd&days={ndias}&interval=daily")
        serie = [round(p[1], 6) for p in h["prices"]][-ndias:]
        if serie: serie[-1] = price
    except Exception: pass
    return {"precio": price, "previo": price / (1 + ch / 100) if ch is not None else None,
            "as_of": dt.datetime.fromtimestamp(d["last_updated_at"], UTC), "intradia": True, "serie": serie, "moneda": "USD"}


# ------------------------------------------------------------------ fuentes: dólar argentino y EUR/USD
def ad_historia(ses, casa):
    h = ses.json(f"https://api.argentinadatos.com/v1/cotizaciones/dolares/{casa}")
    return [(x["fecha"], fnum(x.get("venta"))) for x in h[-120:] if fnum(x.get("venta")) is not None]


def _serie_fx(ses, it, ndias, hoy_art):
    """(serie de días hábiles, valor previo = último dato anterior a hoy)."""
    try: h = ad_historia(ses, it["argentinadatos"])
    except Exception: return [], None
    hab = [(f, v) for f, v in h if dt.date.fromisoformat(f).weekday() < 5]
    prev = next((v for f, v in reversed(hab) if f < hoy_art.isoformat()), None)
    return [v for _, v in hab][-ndias:], prev


def fuente_dolarapi(ses, it, mercado, ndias, ahora):
    lista = ses.json("https://dolarapi.com/v1/dolares")
    a = next((x for x in lista if x.get("casa") == it["dolarapi"]), None)
    if not a or not fnum(a.get("venta")): raise ValueError("sin cotización")
    venta = fnum(a["venta"])
    serie, prev = _serie_fx(ses, it, ndias, a_local("AR", ahora).date())
    if serie: serie = (serie + [venta])[-ndias:] if abs(serie[-1] - venta) > 1e-9 else serie
    return {"precio": venta, "previo": prev, "as_of": parse_iso(a.get("fechaActualizacion")), "intradia": True, "serie": serie, "moneda": "ARS"}


def fuente_argentinadatos(ses, it, mercado, ndias, ahora):
    h = ad_historia(ses, it["argentinadatos"])
    if not h: raise ValueError("historia vacía")
    f, v = h[-1]
    hab = [x for x in h if dt.date.fromisoformat(x[0]).weekday() < 5]
    prev = hab[-2][1] if len(hab) >= 2 else None
    return {"precio": v, "previo": prev, "as_of": cierre_de("AR", dt.date.fromisoformat(f)), "intradia": False,
            "serie": [x[1] for x in hab][-ndias:], "moneda": "ARS"}


def fuente_criptoya(ses, it, mercado, ndias, ahora):
    d = ses.json("https://criptoya.com/api/dolar")
    k = it.get("criptoya")
    if not k: raise ValueError("sin mapeo")
    x = d["oficial"] if k == "oficial" else d[k]["al30"]["24hs"]
    price = fnum(x.get("price"))
    if not price: raise ValueError("sin precio")
    return {"precio": price, "previo": None, "as_of": dt.datetime.fromtimestamp(x["timestamp"], UTC), "intradia": True, "serie": [], "moneda": "ARS"}


def fuente_frankfurter(ses, it, mercado, ndias, ahora):
    hoy = ahora.date()
    d = ses.json(f"https://api.frankfurter.dev/v1/{(hoy - dt.timedelta(days=60)).isoformat()}..{hoy.isoformat()}?base=EUR&symbols=USD")
    filas = sorted((f, v["USD"]) for f, v in d["rates"].items() if "USD" in v)
    if not filas: raise ValueError("sin datos")
    return {"precio": filas[-1][1], "previo": filas[-2][1] if len(filas) > 1 else None,
            "as_of": cierre_de("EU", dt.date.fromisoformat(filas[-1][0])), "intradia": False,
            "serie": [v for _, v in filas][-ndias:], "moneda": "USD"}


def cadena(it, ses, ndias, ahora):
    """Lista [(nombre, callable)] de fuentes en orden de preferencia para un activo."""
    c, m = it["clase"], it.get("mercado", "US")
    f = lambda fn, mk=None: (lambda: fn(ses, it, mk or m, ndias, ahora))
    if c in ("accion", "indice"):
        out = [("cnbc", f(fuente_cnbc))]
        if it.get("nasdaq"): out.append(("nasdaq", f(fuente_nasdaq)))
        if c == "accion" and (it.get("yahoo") or m == "US"): out.append(("yahoo", f(fuente_yahoo)))
        return out
    if c == "cripto":
        return [("binance", f(fuente_binance)), ("coingecko", f(fuente_coingecko)), ("cnbc", f(fuente_cnbc, "US"))] if it.get("cnbc") else \
               [("binance", f(fuente_binance)), ("coingecko", f(fuente_coingecko))]
    if c == "fx_ar":
        return [("dolarapi", f(fuente_dolarapi)), ("argentinadatos", f(fuente_argentinadatos)), ("criptoya", f(fuente_criptoya))]
    if c == "divisa":
        return [("cnbc", f(fuente_cnbc, "FX")), ("frankfurter", f(fuente_frankfurter))]
    return []


# ------------------------------------------------------------------ resolución con respaldo y cache (lógica pura, testeable)
def _valido(r):
    p = r.get("precio")
    if not isinstance(p, (int, float)) or isinstance(p, bool) or not math.isfinite(p) or p <= 0:
        raise ValueError(f"precio inválido: {p!r}")
    if r.get("previo") is not None and (not math.isfinite(r["previo"]) or r["previo"] <= 0): r["previo"] = None
    if r.get("as_of") is not None and not isinstance(r["as_of"], dt.datetime): raise ValueError("as_of inválido")


def _var(p, prev): return (p / prev - 1) * 100 if (p and prev) else None


def resolver(it, fuentes, cache_item, ahora, umbrales=None, feriados=None, cache_max_horas=168):
    """Devuelve el dict final del activo. fuentes: [(nombre, callable -> dict con precio, previo, as_of, intradia, serie)]."""
    clase, mercado = it["clase"], it.get("mercado", {"cripto": "CRIPTO", "fx_ar": "AR", "divisa": "FX"}.get(it["clase"], "US"))
    intentos, cands = [], []
    for nombre, fn in fuentes:
        try:
            r = dict(fn()); _valido(r)
            if r.get("as_of") and r["as_of"] > ahora: r["as_of"] = ahora      # fuentes que solo dan la fecha: no puede ser del futuro
        except Exception as e:
            intentos.append(f"{nombre}: {str(e)[:120]}"); continue
        stale, motivo = evaluar(clase, mercado, r.get("as_of"), r.get("intradia", True), ahora, umbrales, feriados)
        r.update(fuente=nombre, stale=stale, motivo_stale=motivo, desde_cache=False)
        cands.append(r)
        if not stale: break
        intentos.append(f"{nombre}: dato viejo ({motivo})")
    elegido = None
    frescos = [c for c in cands if not c["stale"]]
    if frescos: elegido = frescos[0]
    elif cands: elegido = max(cands, key=lambda c: c["as_of"] or dt.datetime.min.replace(tzinfo=UTC))
    # última opción: último dato bueno guardado
    if (elegido is None or elegido["stale"]) and cache_item and cache_item.get("precio"):
        c_as_of = parse_iso(cache_item.get("as_of"))
        vigente = c_as_of is not None and (ahora - c_as_of).total_seconds() / 3600 <= cache_max_horas
        e_as_of = elegido["as_of"] if elegido else None
        if vigente and (elegido is None or (e_as_of is None or c_as_of > e_as_of)):
            elegido = {k: cache_item.get(k) for k in ("precio", "previo", "serie", "moneda", "intradia")}
            elegido.update(as_of=c_as_of, fuente=f"cache ({cache_item.get('fuente', '?')})", stale=True, desde_cache=True,
                           motivo_stale="no se pudo actualizar; se muestra el último dato bueno")
            elegido["serie"] = elegido.get("serie") or []
    base = {"id": it["id"], "nombre": it.get("nombre", it["id"]), "clase": clase, "mercado": mercado,
            "precio": None, "previo": None, "var_pct": None, "serie": [], "moneda": it.get("moneda"), "fuente": None,
            "fetched_at": iso(ahora), "as_of": None, "stale": True, "motivo_stale": "sin datos", "desde_cache": False,
            "intradia": None, "intentos": intentos}
    if it.get("grupo"): base["grupo"] = it["grupo"]
    if elegido is None: return base
    base.update(precio=elegido["precio"], previo=elegido.get("previo"), serie=list(elegido.get("serie") or []),
                moneda=elegido.get("moneda") or base["moneda"], fuente=elegido["fuente"], as_of=iso(elegido["as_of"]),
                stale=bool(elegido["stale"]), motivo_stale=elegido.get("motivo_stale"), desde_cache=elegido["desde_cache"],
                intradia=elegido.get("intradia"))
    if not elegido["desde_cache"]:
        base["fetched_at"] = iso(ahora)
        if len(base["serie"]) < 2 and cache_item and cache_item.get("serie"):
            base["serie"] = list(cache_item["serie"]); base["serie_de_cache"] = True
    else:
        base["fetched_at"] = cache_item.get("fetched_at") or base["fetched_at"]
    if base["previo"] is None and len(base["serie"]) >= 2 and not elegido["desde_cache"]: base["previo"] = base["serie"][-2]
    base["var_pct"] = _var(base["precio"], base["previo"])
    if elegido["desde_cache"] and cache_item.get("var_pct") is not None: base["var_pct"] = cache_item["var_pct"]
    return base


def actualizar_cache(cache, item):
    """Guarda el dato como 'último bueno' salvo que sea de cache o más viejo que el guardado."""
    if item.get("precio") is None or item.get("desde_cache"): return False
    ant = cache.get(item["id"])
    if ant and parse_iso(ant.get("as_of")) and parse_iso(item.get("as_of")) and parse_iso(item["as_of"]) < parse_iso(ant["as_of"]): return False
    cache[item["id"]] = {k: v for k, v in item.items() if k != "intentos"}
    return True


# ------------------------------------------------------------------ corrida completa
def correr(cfg, cache, ahora=None, solo=None, todos=False, ses=None, cadena_fn=cadena, log=print, prefetch=True):
    ahora = ahora or dt.datetime.now(UTC)
    ses = ses or Sesion()
    ndias = cfg.get("sparkline_dias", 30)
    umbrales = {**UMBRALES_DEFAULT, **cfg.get("umbrales", {})}
    feriados = cfg.get("feriados", {})
    grupos = {"indices": cfg.get("indices", []), "acciones": cfg.get("acciones", []), "fx": cfg.get("fx", [])}
    sel = {k: [x for x in v if (todos or x.get("mostrar", True)) and (not solo or x["id"] in solo)] for k, v in grupos.items()}
    # una sola llamada a CNBC con todos los símbolos (después cada activo la reutiliza)
    simbolos = [x["cnbc"] for v in sel.values() for x in v if x.get("cnbc")]
    qs = {}
    if simbolos and prefetch:
        try: qs = cnbc_cotizaciones(ses, simbolos)
        except Exception as e: log(f"aviso: CNBC (lote) falló: {e}", file=sys.stderr)
    ses.memo["_q"] = qs
    data = {"schema": 1, "generated_at": iso(ahora), "generated_at_art": a_local("AR", ahora).strftime("%Y-%m-%d %H:%M:%S ART"), "version": "byos-probook 1"}
    for g, items in sel.items():
        out = []
        for it in items:
            try:
                r = resolver(it, cadena_fn(it, ses, ndias, ahora), cache.get(it["id"]), ahora, umbrales, feriados, umbrales["cache_max_horas"])
            except Exception as e:      # nada debe tumbar la corrida
                r = resolver(it, [], cache.get(it["id"]), ahora, umbrales, feriados, umbrales["cache_max_horas"])
                r["intentos"].append(f"error interno: {e}")
            actualizar_cache(cache, r)
            out.append(r)
        data[g] = out
    data["mercados"] = {m: abierto(m, ahora, feriados) for m in ("US", "EU", "AR")}
    data["mercado_abierto"] = data["mercados"]["US"]
    todo = [x for g in ("indices", "acciones", "fx") for x in data[g]]
    data["resumen"] = {"total": len(todo), "stale": [x["id"] for x in todo if x["stale"] and x["precio"] is not None],
                       "sin_datos": [x["id"] for x in todo if x["precio"] is None]}
    return data


def _escribir_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)     # atómico: el servidor nunca lee un archivo a medio escribir


def cargar_json(path, defecto):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except Exception: return defecto


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=os.path.join(AQUI, "config.json"))
    ap.add_argument("--out", default=os.path.join(AQUI, "data.json"))
    ap.add_argument("--cache", default=os.path.join(AQUI, "cache.json"))
    ap.add_argument("--solo", default="", help="IDs separados por coma")
    ap.add_argument("--todos", action="store_true", help="incluir también los activos con mostrar=false")
    a = ap.parse_args(argv)
    cfg = cargar_json(a.config, None)
    if cfg is None: print("No pude leer", a.config, file=sys.stderr); return 2
    cache = cargar_json(a.cache, {})
    data = correr(cfg, cache, solo=set(filter(None, a.solo.split(","))) or None, todos=a.todos)
    _escribir_json(a.out, data); _escribir_json(a.cache, cache)
    r = data["resumen"]
    print(f"ok {a.out}: {r['total']} activos; viejos: {r['stale'] or 'ninguno'}; sin datos: {r['sin_datos'] or 'ninguno'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
