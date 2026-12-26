/**
 * Worker delante de GitHub Pages.
 * El TRMNL pide /api/display; acá se elige la PNG con el indicador de batería.
 *
 * Fórmula y umbrales: bloque de constantes para calibrar con mediciones reales.
 */

export const ORIGEN_PAGES_DEFAULT = "https://franjsa86.github.io/trmnl-precios";
export const GITHUB_REPO_DEFAULT = "franjsa86/trmnl-precios";
export const GITHUB_WORKFLOW_DEFAULT = "precios.yml";
export const GITHUB_REF_DEFAULT = "main";
export const GITHUB_API_VERSION = "2022-11-28";
export const GITHUB_USER_AGENT = "trmnl-precios-worker";

// --- calibración (ajustar con logs de Battery-Voltage del equipo) ---
export const VOLT_VACIO = 3.0;       // 0 %
export const VOLT_POR_PCT = 0.012;   // (volt - 3.0) / 0.012
export const PCT_MIN = 0;
export const PCT_MAX = 100;
export const UMBRAL_BAT4 = 75;       // ≥75 % → bat4
export const UMBRAL_BAT3 = 50;       // 50–74 % → bat3
export const UMBRAL_BAT2 = 25;       // 25–49 % → bat2
                                     // <25 % → bat1

const VARIANTES = new Set(["bat4", "bat3", "bat2", "bat1", "charge"]);

export function origenPages(env) {
  return String((env && env.ORIGEN_PAGES) || ORIGEN_PAGES_DEFAULT).replace(/\/$/, "");
}

export function esVerdadero(valor) {
  if (valor == null) return false;
  const s = String(valor).trim().toLowerCase();
  return s === "true" || s === "1" || s === "yes";
}

export function voltajeAPorcentaje(voltaje) {
  if (voltaje == null) return null;
  if (typeof voltaje === "string" && voltaje.trim() === "") return null;
  const v = typeof voltaje === "number" ? voltaje : Number(String(voltaje).trim());
  if (!Number.isFinite(v)) return null;
  // 2 decimales, como el cálculo de TRMNL: evita que 3.90 V caiga en 74.999…
  const pct = Math.round(((v - VOLT_VACIO) / VOLT_POR_PCT) * 100) / 100;
  return Math.min(PCT_MAX, Math.max(PCT_MIN, pct));
}

export function variantePorPorcentaje(pct) {
  if (pct == null || !Number.isFinite(pct)) return null;
  if (pct >= UMBRAL_BAT4) return "bat4";
  if (pct >= UMBRAL_BAT3) return "bat3";
  if (pct >= UMBRAL_BAT2) return "bat2";
  return "bat1";
}

export function leerHeader(headers, nombre) {
  if (!headers) return null;
  if (typeof headers.get === "function") return headers.get(nombre);
  const key = Object.keys(headers).find((k) => k.toLowerCase() === nombre.toLowerCase());
  return key ? headers[key] : null;
}

/**
 * Elige variante según headers del TRMNL.
 * Sin voltaje numérico y sin carga → null (imagen base, sin indicador).
 */
export function elegirVariante(headers) {
  const charging = leerHeader(headers, "Battery-Charging");
  const usb = leerHeader(headers, "USB-Connected");
  const voltRaw = leerHeader(headers, "Battery-Voltage");
  if (esVerdadero(charging) || esVerdadero(usb)) {
    return { variante: "charge", voltaje: parseVoltaje(voltRaw), porcentaje: voltajeAPorcentaje(voltRaw), motivo: "carga" };
  }
  const porcentaje = voltajeAPorcentaje(voltRaw);
  if (porcentaje == null) {
    return { variante: null, voltaje: parseVoltaje(voltRaw), porcentaje: null, motivo: "sin-voltaje" };
  }
  return {
    variante: variantePorPorcentaje(porcentaje),
    voltaje: parseVoltaje(voltRaw),
    porcentaje,
    motivo: "voltaje",
  };
}

function parseVoltaje(raw) {
  if (raw == null || String(raw).trim() === "") return null;
  const v = Number(String(raw).trim());
  return Number.isFinite(v) ? v : null;
}

export function conSufijo(nombre, variante) {
  if (!variante || !VARIANTES.has(variante) || !nombre) return nombre;
  const m = String(nombre).match(/^(.*?)(\.[^.]+)?$/);
  const raiz = m[1];
  const ext = m[2] || "";
  if (raiz.endsWith("_" + variante)) return nombre;
  return `${raiz}_${variante}${ext}`;
}

export function reescribirDisplay(display, variante) {
  if (!variante || !display || typeof display !== "object") return display;
  const out = { ...display };
  if (typeof out.filename === "string") out.filename = conSufijo(out.filename, variante);
  if (typeof out.image_url === "string") {
    try {
      const u = new URL(out.image_url);
      const partes = u.pathname.split("/");
      partes[partes.length - 1] = conSufijo(partes[partes.length - 1], variante);
      u.pathname = partes.join("/");
      out.image_url = u.toString();
    } catch {
      out.image_url = conSufijo(out.image_url, variante);
    }
  }
  return out;
}

function destinoPages(request, env) {
  const url = new URL(request.url);
  return origenPages(env) + url.pathname + url.search;
}

function textoEnv(env, clave, fallback) {
  const valor = env && env[clave];
  if (valor == null) return fallback;
  const texto = String(valor).trim();
  return texto || fallback;
}

export function urlDispatchGithub(env) {
  const repo = textoEnv(env, "GITHUB_REPO", GITHUB_REPO_DEFAULT).replace(/^\/+|\/+$/g, "");
  const workflow = textoEnv(env, "GITHUB_WORKFLOW", GITHUB_WORKFLOW_DEFAULT);
  return `https://api.github.com/repos/${repo}/actions/workflows/${encodeURIComponent(workflow)}/dispatches`;
}

export async function dispararWorkflowGithub(env) {
  const token = env && env.GITHUB_TOKEN;
  if (token == null || String(token).trim() === "") {
    console.log("Aviso: falta el secreto GITHUB_TOKEN; el cron no dispara el workflow de GitHub Actions.");
    return { ok: false, motivo: "sin-token" };
  }
  const ref = textoEnv(env, "GITHUB_REF", GITHUB_REF_DEFAULT);
  const url = urlDispatchGithub(env);
  const resp = await fetch(url, {
    method: "POST",
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${String(token).trim()}`,
      "Content-Type": "application/json",
      "User-Agent": GITHUB_USER_AGENT,
      "X-GitHub-Api-Version": GITHUB_API_VERSION,
    },
    body: JSON.stringify({ ref }),
  });
  if (resp.status === 204 || (resp.status >= 200 && resp.status < 300)) {
    console.log("GitHub dispatch ok: status=%s url=%s ref=%s", resp.status, url, ref);
    return { ok: true, status: resp.status };
  }
  let cuerpo = "";
  try {
    cuerpo = await resp.text();
  } catch (e) {
    cuerpo = String(e);
  }
  console.log("GitHub dispatch error: status=%s cuerpo=%s", resp.status, cuerpo);
  return { ok: false, status: resp.status, cuerpo };
}

async function avisarTelegram(env, texto) {
  const token = env && env.TELEGRAM_BOT_TOKEN;
  const chat = env && env.TELEGRAM_CHAT_ID;
  if (!token || !chat) return;
  const url = `https://api.telegram.org/bot${token}/sendMessage`;
  await fetch(url, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ chat_id: chat, text: texto }),
  });
}

async function leerUltimaVariante(env) {
  if (env && env.ESTADO && typeof env.ESTADO.get === "function") {
    return env.ESTADO.get("ultima-variante");
  }
  return null;
}

async function guardarUltimaVariante(env, variante) {
  if (env && env.ESTADO && typeof env.ESTADO.put === "function") {
    await env.ESTADO.put("ultima-variante", variante || "");
  }
}

async function talVezAlertarBat1(env, ctx, eleccion) {
  if (!env || !env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_CHAT_ID) return;
  if (!env.ESTADO) {
    console.log("alerta bat1 omitida: falta el KV ESTADO para detectar el ingreso a bat1");
    return;
  }
  const previa = await leerUltimaVariante(env);
  const actual = eleccion.variante || "";
  await guardarUltimaVariante(env, actual);
  if (actual !== "bat1" || previa === "bat1") return;
  const v = eleccion.voltaje == null ? "?" : String(eleccion.voltaje);
  const pct = eleccion.porcentaje == null ? "?" : eleccion.porcentaje.toFixed(1);
  const texto = `TRMNL: batería baja (bat1, <25 %). Voltaje ${v} V (~${pct} %).`;
  const tarea = avisarTelegram(env, texto).catch((e) => console.log("telegram error", String(e)));
  if (ctx && typeof ctx.waitUntil === "function") ctx.waitUntil(tarea);
  else await tarea;
}

async function manejarDisplay(request, env, ctx) {
  const pages = await fetch(origenPages(env) + "/api/display", {
    headers: { Accept: "application/json" },
  });
  const cuerpo = await pages.text();
  if (!pages.ok) {
    return new Response(cuerpo, { status: pages.status, headers: pages.headers });
  }
  let display;
  try {
    display = JSON.parse(cuerpo);
  } catch {
    return new Response(cuerpo, {
      status: pages.status,
      headers: { "content-type": pages.headers.get("content-type") || "application/json" },
    });
  }

  const eleccion = elegirVariante(request.headers);
  console.log(
    "Battery-Voltage=%s variante=%s pct=%s charging=%s usb=%s",
    leerHeader(request.headers, "Battery-Voltage"),
    eleccion.variante || "base",
    eleccion.porcentaje == null ? "" : eleccion.porcentaje.toFixed(2),
    leerHeader(request.headers, "Battery-Charging"),
    leerHeader(request.headers, "USB-Connected"),
  );

  const salida = reescribirDisplay(display, eleccion.variante);
  await talVezAlertarBat1(env, ctx, eleccion);

  return new Response(JSON.stringify(salida), {
    status: 200,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === "/api/display" || url.pathname === "/api/display/") {
      return manejarDisplay(request, env, ctx);
    }
    const dest = destinoPages(request, env);
    const headers = new Headers(request.headers);
    headers.delete("host");
    return fetch(dest, {
      method: request.method,
      headers,
      body: request.method === "GET" || request.method === "HEAD" ? undefined : request.body,
      redirect: "manual",
    });
  },

  async scheduled(controller, env, ctx) {
    await dispararWorkflowGithub(env);
  },
};
