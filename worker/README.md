# Worker de TRMNL Precios (Cloudflare)

Este Worker hace dos cosas:

1. **Cron cada 15 minutos.** El handler `scheduled` dispara `workflow_dispatch` del workflow `precios.yml` en `main`.
2. **Pantalla con batería.** El TRMNL pide `/api/display`; el Worker lee `Battery-Voltage` (y, si vienen, `Battery-Charging` o `USB-Connected`) y devuelve el JSON con la PNG que ya trae el indicador.

URL de producción: `https://trmnl-precios.franjsa86.workers.dev`

Hace falta el plan gratuito de [Cloudflare Workers](https://workers.cloudflare.com/). No hace falta dominio propio.

## Desplegar

1. En GitHub tiene que estar publicado este código. Pages genera `…_bat4.png`, `…_bat3.png`, `…_bat2.png`, `…_bat1.png` y `…_charge.png` en cada corrida.
2. Creá un token fine-grained de GitHub, solo para `franjsa86/trmnl-precios`, con **Actions: Read and write**.
3. En esta carpeta:

```bash
cd worker
npx wrangler login
npx wrangler secret put GITHUB_TOKEN
npx wrangler deploy
```

El Cron Trigger queda en `[triggers]` de `wrangler.toml`: `*/15 * * * *` (UTC).

Variables opcionales, con estos defaults:

| Variable | Default |
|---|---|
| `GITHUB_REPO` | `franjsa86/trmnl-precios` |
| `GITHUB_WORKFLOW` | `precios.yml` |
| `GITHUB_REF` | `main` |
| `ORIGEN_PAGES` | `https://franjsa86.github.io/trmnl-precios` |

Si falta `GITHUB_TOKEN`, el cron escribe un aviso en el log y no llama a GitHub. Si GitHub no responde 2xx, el log guarda el status y el cuerpo del error.

4. En el TRMNL, API Server **sin barra final**:

```
https://trmnl-precios.franjsa86.workers.dev
```

## Qué hace en `/api/display`

1. Pide `https://franjsa86.github.io/trmnl-precios/api/display`.
2. Elige la variante:
   - `Battery-Charging: true` (también `1`) o `USB-Connected: true` → `charge`
   - si no, con `Battery-Voltage` calcula `pct = (voltaje - 3.0) / 0.012` (acotado a 0–100) y usa `bat4` (≥75 %), `bat3` (50–74 %), `bat2` (25–49 %) o `bat1` (<25 %)
   - si no hay voltaje numérico → deja la imagen base
3. Reescribe `image_url` a esa PNG y agrega el sufijo al `filename` para que el firmware baje la pantalla aunque el horario de precios no haya cambiado.
4. Escribe en el log `Battery-Voltage` y la variante elegida.

Los umbrales y la fórmula están al inicio de `index.js`. En Cloudflare: **Workers & Pages → trmnl-precios → Logs**.

Cualquier otra ruta (`/api/setup`, `/screens/…`, `/`) se reenvía tal cual a GitHub Pages.

## Telegram (opcional)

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
# imagen base en Pages
curl -s https://franjsa86.github.io/trmnl-precios/api/display

# el Worker, con voltaje de ejemplo
curl -s -H "Battery-Voltage: 3.25" https://trmnl-precios.franjsa86.workers.dev/api/display
```

En la respuesta, `filename` tiene que terminar en `_bat1.png` y esa URL tiene que devolver un PNG 800×480.

Tests:

```bash
npm test
```
