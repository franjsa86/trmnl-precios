# TRMNL Precios

Tablero minimalista de precios financieros para un TRMNL de 7,5" (800×480, blanco y negro, PNG de 1 bit). Muestra cotizaciones y variaciones. No hay montos de cartera, cuentas ni servicios pagos.

## Arquitectura

```
Cloudflare Worker  --cada 15 min-->  GitHub Actions  -->  GitHub Pages
https://trmnl-precios.franjsa86.workers.dev              https://franjsa86.github.io/trmnl-precios
        ^                                                      |
        |                                                      |
        +---------------- TRMNL consulta /api/display ---------+
                         (lee Battery-Voltage y elige la PNG)
```

1. El **Cloudflare Worker** dispara cada 15 minutos el workflow `precios.yml` (`workflow_dispatch` sobre `main`).
2. **GitHub Actions** baja precios públicos, dibuja la pantalla base y cinco variantes de batería, y publica todo en **GitHub Pages**.
3. El **TRMNL** pide `/api/display` al Worker. El Worker lee el header `Battery-Voltage` (y, si vienen, `Battery-Charging` o `USB-Connected`) y devuelve el JSON con la variante correcta.

Un push a `main` también publica. GitHub conserva un cron de respaldo una vez por hora (minuto 8 UTC) y, el día 1 de cada mes, un commit vacío para que ese respaldo no se apague a los 60 días. El reloj de 15 minutos es el Cron Trigger del Worker.

## Qué se ve

Estilo `tablero_medio_b`: fondo blanco, texto negro.

Arriba, de izquierda a derecha: S&P 500, Nasdaq, Bitcoin, dólar MEP y dólar CCL. Abajo, dos filas de cinco con precio, variación y minigráfico: AMZN, META, KO, PFE y GGAL; después MSFT, TSLA, MCD, NU y MELI. Abajo a la derecha, fecha y hora de Argentina. A la izquierda del pie: «Gráficos: 30 ruedas · BTC: 30 días», o «Con retraso» / «Sin conexión» si corresponde.

## Indicador de batería

En el centro del pie hay un círculo negro de 15 px, cortado en cuartos limpios y sin contorno. Lo vacío queda blanco.

| Variante | Significado |
|---|---|
| `bat4` | 75 % o más: disco lleno |
| `bat3` | 50–74 %: tres cuartos |
| `bat2` | 25–49 %: mitad |
| `bat1` | menos de 25 %: un cuarto |
| `charge` | rayo: el equipo está cargando o con USB |

La imagen base de Pages no lleva símbolo. El Worker elige la variante.

## Editar activos y orden

La lista está en `config.json`. El orden de `indices`, `fx` y `acciones` es el orden en pantalla. El campo `grupo` solo ordena la lista; no se dibuja. `refresh_seg` es 900 (15 minutos).

## Configurar el TRMNL

1. Mantené **KEY3** entre 5 y 10 segundos.
2. Conectate al Wi-Fi `TRMNL`.
3. Abrí `http://4.3.2.1`.
4. En Custom / API Server pegá, **sin barra final**:

```
https://trmnl-precios.franjsa86.workers.dev
```

## Secretos en Cloudflare

El cron necesita el secreto `GITHUB_TOKEN`: un token fine-grained, solo sobre este repo, con permiso **Actions: Read and write**.

```bash
cd worker
npx wrangler secret put GITHUB_TOKEN
npx wrangler deploy
```

Opcional: `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` para un aviso al entrar en `bat1`. Detalle en `worker/README.md`.

## Cómo saber si está sano

- En [Actions](https://github.com/franjsa86/trmnl-precios/actions), el workflow `precios-trmnl` tiene corridas `workflow_dispatch` más o menos cada 15 minutos, en verde.
- En Cloudflare: **Workers & Pages → trmnl-precios → Logs**. Un dispatch correcto deja `GitHub dispatch ok` con status 204.
- `https://trmnl-precios.franjsa86.workers.dev/api/display` responde 200. Con `Battery-Voltage`, `filename` termina en `_bat4`, `_bat3`, `_bat2`, `_bat1` o `_charge`.

## De dónde salen los precios

Fuentes públicas, sin clave: CNBC, Nasdaq, Yahoo, Binance, CoinGecko, DolarAPI, ArgentinaDatos y CriptoYa. Si una no responde, se prueba otra. Si ninguna da un dato fresco, queda el último guardado, marcado con retraso.

## Tests

```bash
python3 test_bateria.py
cd worker && npm test
```
