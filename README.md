# TRMNL Precios

Pantalla de cotizaciones para un TRMNL 7.5" (Seeed OG DIY kit, 800×480). Muestra precios y variaciones, nada más: no hay montos ni cantidades de una cartera, ni acceso a cuentas.

## URL para el equipo

En el portal del TRMNL, en **API server** (Advanced Settings → Server), pegá exactamente esto, sin barra al final y sin `/api`:

https://franjsa86.github.io/trmnl-precios

El equipo pide `https://franjsa86.github.io/trmnl-precios/api/setup` y `.../api/display`, y baja la imagen que le devuelve `image_url`.

## Qué se ve

Arriba: S&P 500, Nasdaq, dólar MEP, dólar CCL y Bitcoin. Abajo, con minigráfico: MELI, MSFT, NU, AMZN, MCD, TSLA, PFE, PEP, DOW y GIS. A la derecha, abajo, la fecha y la hora de Argentina.

## Cada cuánto se actualiza

GitHub Actions baja los precios y publica la pantalla. También corre cuando hay un cambio en `main`.

- Lunes a viernes, de 10:30 a 17:30 (hora de Argentina): cada 15 minutos. El reloj de GitHub va unos minutos corrido para no caer justo en el cambio de hora. El equipo vuelve a preguntar a los 900 segundos.
- El resto del tiempo, fines de semana incluidos: una vez por hora. El equipo vuelve a los 3600 segundos.

GitHub a veces corre el cron varios minutos tarde y alguna vez lo saltea. La primera consulta de la mañana puede tardar hasta una hora en enterarse de que ya es horario de rueda, porque el equipo duerme con el intervalo que le dijeron la vez anterior.

Los precios salen de fuentes públicas, sin clave y sin suscripción: CNBC, Nasdaq, Yahoo, Binance, CoinGecko, DolarAPI, ArgentinaDatos y CriptoYa. No son APIs oficiales (salvo las del dólar) y pueden fallar, atrasarse o cambiar. Si una no responde, se prueba otra. Si ninguna da un dato fresco, queda el último que se pudo guardar, marcado con retraso.

La lista de tickers está en `config.json`.
