#!/usr/bin/env python3
"""Pruebas del indicador de batería: bitmaps, PNG 1 bit y hueco del pie."""
import os, struct, sys, tempfile, unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import render  # noqa: E402


def _data(pie_stale=False):
    def act(id_, nombre, precio, var, clase="accion"):
        serie = [precio * (0.98 + 0.002 * i) for i in range(30)]
        return {
            "id": id_, "nombre": nombre, "precio": precio, "var_pct": var,
            "serie": serie, "stale": pie_stale, "clase": clase, "moneda": "USD",
        }
    return {
        "generated_at": "2026-12-26T13:30:00+00:00",
        "indices": [
            act("SPX", "S&P 500", 7430.93, 0.71, "indice"),
            act("NDX", "Nasdaq", 25187, 0.63, "indice"),
            act("BTC", "Bitcoin", 49292, -0.50, "cripto"),
        ],
        "fx": [
            {**act("MEP", "Dólar MEP", 1929, 0.0, "fx_ar"), "moneda": "ARS"},
            {**act("CCL", "Dólar CCL", 1751, 0.0, "fx_ar"), "moneda": "ARS"},
        ],
        "acciones": [
            act("AMZN", "Amazon", 274.21, 0.35),
            act("META", "Meta", 736.89, 0.91),
            act("KO", "Coca-Cola", 94.07, 0.51),
            act("PFE", "Pfizer", 26.71, 0.98),
            act("GGAL", "Galicia", 31.96, -0.34),
            act("MSFT", "Microsoft", 466.63, 1.40),
            act("TSLA", "Tesla", 393.52, -0.13),
            act("MCD", "McDonald's", 287.03, 0.77),
            act("NU", "Nu", 13.41, 1.28),
            act("MELI", "MercadoLibre", 1529.80, 0.82),
        ],
    }


def _png_ihdr(path):
    with open(path, "rb") as f:
        blob = f.read(33)
    w, h, depth, color = struct.unpack(">IIBB", blob[16:26])
    return w, h, depth, color


def _negro(im, x, y):
    return im.getpixel((x, y)) < 128


class TestBitmaps(unittest.TestCase):
    def test_bitmaps_15x15(self):
        for nombre, filas in render.BATERIAS.items():
            self.assertEqual(len(filas), 15, nombre)
            for fila in filas:
                self.assertEqual(len(fila), 15, nombre)
                self.assertTrue(set(fila) <= {".", "#"}, nombre)

    def test_bat4_simetrico(self):
        filas = render.BATERIAS["bat4"]
        self.assertEqual(list(filas), [f[::-1] for f in filas])
        self.assertEqual(list(filas), list(filas)[::-1])

    def test_bat2_es_mitad_derecha_de_bat4(self):
        for lleno, mitad in zip(render.BATERIAS["bat4"], render.BATERIAS["bat2"]):
            self.assertEqual(mitad, "......." + lleno[7:])

    def test_bat1_es_cuarto_de_bat2(self):
        for mitad, cuarto in zip(render.BATERIAS["bat2"][:8], render.BATERIAS["bat1"][:8]):
            self.assertEqual(cuarto, mitad)
        self.assertTrue(all(f == "." * 15 for f in render.BATERIAS["bat1"][8:]))

    def test_bat3_es_bat4_sin_cuarto_superior_izquierdo(self):
        lleno = render.BATERIAS["bat4"]
        tres = render.BATERIAS["bat3"]
        for y in range(15):
            for x in range(15):
                if y < 8 and x < 7:
                    self.assertEqual(tres[y][x], ".", (x, y))
                else:
                    self.assertEqual(tres[y][x], lleno[y][x], (x, y))

    def test_charge_8x15(self):
        negros = [(x, y) for y, f in enumerate(render.BATERIAS["charge"]) for x, c in enumerate(f) if c == "#"]
        xs = [p[0] for p in negros]
        ys = [p[1] for p in negros]
        self.assertEqual(max(xs) - min(xs) + 1, 8)
        self.assertEqual(max(ys) - min(ys) + 1, 15)


class TestPantalla(unittest.TestCase):
    def test_base_sin_indicador_y_variantes_solo_cambian_el_pie(self):
        data = _data()
        base = render.dibujar(data)
        self.assertEqual(base.size, (800, 480))
        extremos = base.getextrema()
        self.assertEqual(extremos, (0, 255))
        # centro del pie, donde iría la bolita, sigue blanco en la base
        for y in range(render.BAT_TOP, render.BAT_TOP + 15):
            for x in range(render.BAT_LEFT, render.BAT_LEFT + 15):
                self.assertFalse(_negro(base, x, y), (x, y))

        for var in render.VARIANTES_BATERIA:
            im = render.estampar_bateria(base, var)
            distintos = 0
            for y in range(480):
                for x in range(800):
                    a, b = base.getpixel((x, y)), im.getpixel((x, y))
                    if a != b:
                        distintos += 1
                        self.assertTrue(render.BAT_LEFT <= x < render.BAT_LEFT + 15)
                        self.assertTrue(render.BAT_TOP <= y < render.BAT_TOP + 15)
                        self.assertEqual(b, 0)
            esperados = sum(c == "#" for f in render.BATERIAS[var] for c in f)
            self.assertEqual(distintos, esperados, var)

    def test_no_pisa_leyenda_ni_fecha(self):
        for stale in (False, True):
            base = render.dibujar(_data(pie_stale=stale))
            im = render.estampar_bateria(base, "bat4")
            # tinta del pie fuera de la bolita: igual a la base
            for y in range(448, 480):
                for x in range(800):
                    if render.BAT_LEFT <= x < render.BAT_LEFT + 15 and render.BAT_TOP <= y < render.BAT_TOP + 15:
                        continue
                    self.assertEqual(base.getpixel((x, y)), im.getpixel((x, y)), (x, y, stale))
            # hay hueco blanco entre leyenda y bolita, y entre bolita y fecha
            izq = max(x for y in range(455, 475) for x in range(0, 390) if _negro(im, x, y))
            der = min(x for y in range(455, 475) for x in range(410, 800) if _negro(im, x, y))
            self.assertLess(izq, render.BAT_LEFT - 8, stale)
            self.assertGreater(der, render.BAT_LEFT + 15 + 8, stale)

    def test_png_1bit_y_nombres(self):
        data = _data()
        with tempfile.TemporaryDirectory() as tmp:
            nombre = "tablero_medio_b-20261226-103000.png"
            escritos = render.png_variantes(tmp, nombre, data)
            self.assertEqual(set(escritos), {None, *render.VARIANTES_BATERIA})
            for var, (ruta, peso, im) in escritos.items():
                self.assertTrue(os.path.isfile(ruta), var)
                self.assertEqual(_png_ihdr(ruta), (800, 480, 1, 0), var)
                self.assertLessEqual(peso, 90000, var)
                if var:
                    self.assertTrue(ruta.endswith(f"_{var}.png"))
            # la base publicada no lleva sufijo
            self.assertTrue(escritos[None][0].endswith(nombre))


if __name__ == "__main__":
    unittest.main()
