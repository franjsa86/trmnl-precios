# Worker de batería (Cloudflare)

Este Worker se pone **delante** de GitHub Pages. El TRMNL sigue pidiendo `/api/display`; el Worker lee `Battery-Voltage` (y, si vienen, `Battery-Charging` o `USB-Connected`) y devuelve el JSON con la PNG que ya trae la bolita.

Si el equipo apunta directo a `https://franjsa86.github.io/trmnl-precios`, no cambia nada: ve la imagen base, sin indicador.

Hace falta el plan gratuito de [Cloudflare Workers](https://workers.cloudflare.com/). No hace falta dominio propio: alcanza `*.workers.dev`.

## Antes de desplegar

1. En GitHub tiene que estar publicado este código (Pages ya genera `…_bat4.png`, `…_bat3.png`, `…_bat2.png`, `…_bat1.png` y `…_charge.png` en cada corrida).
2. Instalá [Node.js](https://nodejs.org/) y, en esta carpeta:

```bash
cd worker
npx wrangler login
npx wrangler deploy
```

Wrangler muestra una URL del estilo `https://trmnl-precios.<tu-subdominio>.workers.dev`.

3. En el TRMNL: **API server**, sin barra al final y sin `/api`:

```
https://trmnl-precios.<tu-subdominio>.workers.dev
```

## Qué hace en `/api/display`

1. Pide `https://franjsa86.github.io/trmnl-precios/api/display`.
2. Elige la variante:
   - `Battery-Charging: true` (también `1`) o `USB-Connected: true` → `charge`
   - si no, con `Battery-Voltage` calcula  
     `pct = (voltaje - 3.0) / 0.012` (acotado a 0–100)  
     y usa `bat4` (≥75 %), `bat3` (50–74 %), `bat2` (25–49 %) o `bat1` (<25 %)
   - si no hay voltaje numérico → deja la imagen base
3. Reescribe `image_url` a esa PNG y agrega el sufijo al `filename` (por ejemplo `_bat1`) para que el firmware baje la pantalla aunque el horario de precios no haya cambiado.
4. Escribe en el log `Battery-Voltage` y la variante elegida.

Los umbrales y la fórmula están al inicio de `index.js`, para calibrarlos cuando tengas mediciones reales del equipo. En Cloudflare: **Workers & Pages → trmnl-precios → Logs**.

Cualquier otra ruta (`/api/setup`, `/screens/…`, `/`) se reenvía tal cual a GitHub Pages.

## Telegram (opcional, apagado)

Si no configurás nada, el Worker funciona igual.

Para un aviso **al entrar** en `bat1` (<25 %):

1. Creá un bot con [@BotFather](https://t.me/BotFather) y anotá el token. El `chat_id` es el de tu chat con el bot.
2. Creá el KV (hace falta para no mandar el aviso en cada poll de 15 minutos):

```bash
npx wrangler kv namespace create ESTADO
```

3. Pegá el `id` en `wrangler.toml` (bloque `[[kv_namespaces]]`) y volvé a desplegar.
4. Guardá los secretos (no van al repo):

```bash
npx wrangler secret put TELEGRAM_BOT_TOKEN
npx wrangler secret put TELEGRAM_CHAT_ID
```

Sin KV, aunque existan los secretos, no se envía el aviso.

## Prueba rápida

```bash
# imagen base (como si Pages atendiera al equipo)
curl -s https://franjsa86.github.io/trmnl-precios/api/display

# el Worker, con voltaje de ejemplo
curl -s -H "Battery-Voltage: 3.25" https://trmnl-precios.<tu-subdominio>.workers.dev/api/display
```

En la respuesta, `filename` tiene que terminar en `_bat1.png` y esa URL tiene que devolver un PNG 800×480.

Tests del mapeo:

```bash
node --test test_mapeo.mjs
```
