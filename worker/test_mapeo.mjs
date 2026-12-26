import { describe, it } from "node:test";
import assert from "node:assert/strict";
import worker, {
  voltajeAPorcentaje,
  variantePorPorcentaje,
  elegirVariante,
  conSufijo,
  reescribirDisplay,
  esVerdadero,
} from "./index.js";

describe("voltaje → porcentaje", () => {
  it("usa (v - 3.0) / 0.012 y acota 0–100", () => {
    assert.equal(voltajeAPorcentaje(3.0), 0);
    assert.equal(voltajeAPorcentaje(3.3), 25);
    assert.equal(voltajeAPorcentaje(3.6), 50);
    assert.equal(voltajeAPorcentaje(3.9), 75);
    assert.equal(voltajeAPorcentaje(4.2), 100);
    assert.equal(voltajeAPorcentaje(2.5), 0);
    assert.equal(voltajeAPorcentaje(4.5), 100);
    assert.equal(voltajeAPorcentaje("3.6"), 50);
  });

  it("rechaza valores no numéricos", () => {
    assert.equal(voltajeAPorcentaje(null), null);
    assert.equal(voltajeAPorcentaje(""), null);
    assert.equal(voltajeAPorcentaje("n/a"), null);
    assert.equal(voltajeAPorcentaje(undefined), null);
  });
});

describe("umbrales de variante", () => {
  it("parte en 75 / 50 / 25", () => {
    assert.equal(variantePorPorcentaje(100), "bat4");
    assert.equal(variantePorPorcentaje(75), "bat4");
    assert.equal(variantePorPorcentaje(74.9), "bat3");
    assert.equal(variantePorPorcentaje(50), "bat3");
    assert.equal(variantePorPorcentaje(49.9), "bat2");
    assert.equal(variantePorPorcentaje(25), "bat2");
    assert.equal(variantePorPorcentaje(24.9), "bat1");
    assert.equal(variantePorPorcentaje(0), "bat1");
  });
});

describe("headers del TRMNL", () => {
  it("elige charge si Battery-Charging o USB-Connected", () => {
    assert.equal(elegirVariante({ "Battery-Charging": "true", "Battery-Voltage": "3.2" }).variante, "charge");
    assert.equal(elegirVariante({ "Battery-Charging": "1" }).variante, "charge");
    assert.equal(elegirVariante({ "USB-Connected": "true", "Battery-Voltage": "4.1" }).variante, "charge");
    assert.equal(esVerdadero("false"), false);
    assert.equal(elegirVariante({ "USB-Connected": "false", "Battery-Voltage": "4.2" }).variante, "bat4");
  });

  it("sin header o voltaje no numérico deja la imagen base", () => {
    assert.equal(elegirVariante({}).variante, null);
    assert.equal(elegirVariante({ "Battery-Voltage": "abc" }).variante, null);
    assert.equal(elegirVariante({ "Battery-Charging": "false" }).variante, null);
  });

  it("mapea voltajes de ejemplo", () => {
    assert.equal(elegirVariante({ "Battery-Voltage": "4.20" }).variante, "bat4");
    assert.equal(elegirVariante({ "Battery-Voltage": "3.90" }).variante, "bat4");
    assert.equal(elegirVariante({ "Battery-Voltage": "3.89" }).variante, "bat3");
    assert.equal(elegirVariante({ "Battery-Voltage": "3.60" }).variante, "bat3");
    assert.equal(elegirVariante({ "Battery-Voltage": "3.59" }).variante, "bat2");
    assert.equal(elegirVariante({ "Battery-Voltage": "3.30" }).variante, "bat2");
    assert.equal(elegirVariante({ "Battery-Voltage": "3.29" }).variante, "bat1");
  });
});

describe("filename e image_url", () => {
  it("agrega el sufijo para que el firmware refresque", () => {
    assert.equal(conSufijo("tablero_medio_b-20261226-103000.png", "bat1"), "tablero_medio_b-20261226-103000_bat1.png");
    const out = reescribirDisplay(
      {
        image_url: "https://franjsa86.github.io/trmnl-precios/screens/tablero_medio_b-20261226-103000.png",
        filename: "tablero_medio_b-20261226-103000.png",
      },
      "bat2",
    );
    assert.equal(out.filename, "tablero_medio_b-20261226-103000_bat2.png");
    assert.equal(
      out.image_url,
      "https://franjsa86.github.io/trmnl-precios/screens/tablero_medio_b-20261226-103000_bat2.png",
    );
  });

  it("no toca el JSON si no hay variante", () => {
    const src = { filename: "a.png", image_url: "https://x/a.png" };
    assert.deepEqual(reescribirDisplay(src, null), src);
  });
});

describe("handler /api/display", () => {
  it("reescribe image_url y filename según Battery-Voltage", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = async (url) => {
      assert.equal(String(url), "https://franjsa86.github.io/trmnl-precios/api/display");
      return new Response(
        JSON.stringify({
          status: 0,
          image_url: "https://franjsa86.github.io/trmnl-precios/screens/tablero_medio_b-20261226-103000.png",
          filename: "tablero_medio_b-20261226-103000.png",
          refresh_rate: 900,
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      );
    };
    try {
      const req = new Request("https://trmnl-precios.example.workers.dev/api/display", {
        headers: { "Battery-Voltage": "3.25" },
      });
      const resp = await worker.fetch(req, {}, {});
      assert.equal(resp.status, 200);
      const body = await resp.json();
      assert.equal(body.filename, "tablero_medio_b-20261226-103000_bat1.png");
      assert.equal(
        body.image_url,
        "https://franjsa86.github.io/trmnl-precios/screens/tablero_medio_b-20261226-103000_bat1.png",
      );
    } finally {
      globalThis.fetch = original;
    }
  });

  it("sin voltaje deja la imagen base", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = async () =>
      new Response(
        JSON.stringify({
          image_url: "https://franjsa86.github.io/trmnl-precios/screens/tablero_medio_b-20261226-103000.png",
          filename: "tablero_medio_b-20261226-103000.png",
        }),
        { status: 200 },
      );
    try {
      const req = new Request("https://example.workers.dev/api/display");
      const body = await (await worker.fetch(req, {}, {})).json();
      assert.equal(body.filename, "tablero_medio_b-20261226-103000.png");
    } finally {
      globalThis.fetch = original;
    }
  });
});
