# TRMNL Precios

Pantalla de cotizaciones para un TRMNL 7.5" (Seeed OG DIY kit, 800×480, firmware 1.5.12). Muestra precios y variaciones, nada más: no hay montos ni cantidades de una cartera, ni acceso a cuentas, ni servicios pagos, ni la nube de TRMNL.

## Cómo está armado

Un script baja precios públicos, dibuja un PNG y deja dos JSON. GitHub Actions publica eso en GitHub Pages. El equipo no habla con un servidor propio: lee el sitio como si lo fuera.

1. `fetch_data.py` baja las cotizaciones y arma `data.json` (y `cache.json`, el último dato bueno).
2. `render.py` dibuja el estilo `tablero_medio_b`.
3. `build_site.py` escribe el sitio:
   - `api/setup` y `api/display`: JSON sin extensión. El firmware pide exactamente esas rutas y solo acepta HTTP 200. Un directorio con `index.html` haría que Pages responda 301, y el equipo no sigue esa redirección.
   - `screens/tablero_medio_b-AAAAMMDD-HHMMSS.png`: un archivo nuevo en cada corrida, así el equipo la vuelve a bajar. `image_url` es una URL https absoluta.
   - En la misma pasada, sin volver a bajar precios, se publican cinco PNG más con la bolita de batería: `…_bat4.png`, `…_bat3.png`, `…_bat2.png`, `…_bat1.png` y `…_charge.png`.
4. El workflow sube esa carpeta como artifact y la despliega en Pages. Las imágenes no se commitean.

En el equipo, **API server** (Advanced Settings → Server), sin barra al final y sin `/api`:

https://franjsa86.github.io/trmnl-precios

Así el equipo ve la pantalla de siempre, sin indicador. Para mostrar la batería, el API server tiene que ser el Worker de `worker/` (ver `worker/README.md`): Pages no lee el voltaje.

El equipo hace `GET /api/setup` y `GET /api/display`, y baja el `image_url` que le devuelven. En `api/display` le pedimos que vuelva a los **900 segundos** (15 minutos), a toda hora.

## Qué se ve

Diseño `tablero_medio_b`: fondo blanco, texto negro, PNG de 1 bit, 800×480.

Arriba, de izquierda a derecha: S&P 500, Nasdaq, Bitcoin, dólar MEP y dólar CCL. Abajo, en la misma grilla de siempre (dos filas de cinco), con precio, variación y minigráfico: AMZN, META, KO, PFE y GGAL; abajo MSFT, TSLA, MCD, NU y MELI. Abajo a la derecha, la fecha y la hora de Argentina. Si un dato viene atrasado, aparece «Con retraso»; si no hay ninguno fresco, «Sin conexión».

Cuando el equipo pasa por el Worker, en el centro del pie (x=400) aparece una bolita de 15 px, sin texto ni números: disco lleno (≥75 %), tres cuartos, mitad, un cuarto (<25 %) o un rayo si está cargando. Lo vacío queda blanco, sin contorno.

La lista está en `config.json`. El campo `grupo` (Tecnológicas, LATAM, USA defensivas) solo ordena la lista; no se dibuja. Ahí no hay cantidades ni un ranking de la cartera. GGAL es el ADR de Grupo Financiero Galicia; KO es Coca-Cola.

## Cada cuánto se actualiza

El reloj es [cron-job.org](https://cron-job.org), no el schedule de GitHub. Desde el 16/12/2026 a las 21:36 (hora de Argentina) el job **TRMNL precios – GitHub dispatch** pega cada 15 minutos, las 24 horas, con zona `America/Argentina/Buenos_Aires`.

| | |
|---|---|
| Método | `POST` |
| URL | `https://api.github.com/repos/franjsa86/trmnl-precios/actions/workflows/precios.yml/dispatches` |
| Cuerpo | `{"ref":"main"}` |
| Headers | `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28` |
| Respuesta esperada | **204** (sin cuerpo) |

El token es uno fine-grained, de nombre `cron-trmnl`, con permiso **Actions: Read and write**, solo sobre este repo, y vence el **16/12/2027**. No va en el repo ni en este README.

Además:

- Un push a `main` también publica (sirve cuando cambia el código).
- GitHub tiene un cron de respaldo, una vez por hora en el minuto 8 (UTC, que en Argentina es el mismo minuto). Está corrido a propósito para no caer encima de un `*/15` (:00, :15, :30, :45). GitHub lo demora y a veces no lo corre: no es el reloj.
- El día 1 de cada mes hay un commit vacío. Sin commits, GitHub apaga ese cron de respaldo a los 60 días. El disparo de cron-job.org no se apaga por inactividad; el commit vacío es solo para el respaldo.

Las corridas van en cola (`concurrency` grupo `precios`, sin cancelar la que está en curso). Publicar no hace `git push`. El único push del workflow es el commit vacío mensual, con `git pull --rebase` y hasta 4 intentos, por si `main` se movió.

## Renovar el token antes del 16/12/2027

1. En GitHub: Settings → Developer settings → Personal access tokens → Fine-grained tokens. Creá uno nuevo, solo para `franjsa86/trmnl-precios`, con **Actions: Read and write**, y una fecha de vencimiento.
2. En cron-job.org, editá el job **TRMNL precios – GitHub dispatch** y reemplazá el valor del header `Authorization`. El header queda `Bearer <el token nuevo>`.
3. Apretá **Test**. Tiene que responder **204**.
4. Borrá el token viejo cuando el nuevo ya disparó una corrida.
5. No pegues el token en el repo, en un issue ni en un commit.

## Cómo saber si está sano

- En cron-job.org, el historial del job tiene que decir **204**.
- En [Actions](https://github.com/franjsa86/trmnl-precios/actions), el workflow `precios-trmnl` tiene que tener corridas `workflow_dispatch` más o menos cada 15 minutos, en verde.
- `https://franjsa86.github.io/trmnl-precios/api/display` responde 200, sin redirección, y el `image_url` cambia de nombre en cada corrida. La imagen es un PNG de 800×480 y 1 bit.

Pages puede cachear `api/display` hasta 10 minutos (`Cache-Control: max-age=600`). El archivo de la imagen es nuevo en cada corrida, así que cuando el JSON se renueva el equipo baja la pantalla nueva.

## Si algo falla

- **401**: el header `Authorization` no está, el token se revocó o se venció.
- **403**: el token no tiene Actions en escritura, es de otro repo, o Pages no está habilitado.
- **422**: el cuerpo no es `{"ref":"main"}`, o `main` no existe. El workflow tiene que estar en la rama por defecto.
- **Pages no cambia**: la corrida de Actions falló (mirá el log), el CDN todavía sirve el JSON viejo (esperá esos 10 minutos), o el equipo sigue con `refresh_rate` viejo y duerme una hora. Con el JSON actual vuelve cada 15 minutos.
- **404 Site not found**: en el repo, Settings → Pages → Build and deployment → Source tiene que ser **GitHub Actions**.

## Indicador de batería

La imagen por defecto de Pages no lleva símbolo. El Worker elige la variante según los headers del TRMNL. Instrucciones de despliegue: `worker/README.md`.

## Notebook de respaldo

Si Pages no se puede usar, el mismo servidor corre en la notebook (Windows), en `C:\Users\Fran\trmnl-precios`, puerto **4567**, tarea programada **TRMNL Precios**.

En el equipo, reemplazá el API server por esta URL, sin barra al final y sin `/api`:

https://192.168.1.7:4567

La notebook tiene que estar prendida y en la red de casa. Para volver a Pages, pegá de nuevo `https://franjsa86.github.io/trmnl-precios`.

## De dónde salen los precios

Fuentes públicas, sin clave: CNBC, Nasdaq, Yahoo, Binance, CoinGecko, DolarAPI, ArgentinaDatos y CriptoYa. No son APIs oficiales (salvo las del dólar) y pueden fallar, atrasarse o bloquear la IP de GitHub. Si una no responde, se prueba otra. Si ninguna da un dato fresco, queda el último guardado en `cache.json`, marcado con retraso. Binance a veces responde 451 según la IP; en ese caso Bitcoin sale de CoinGecko.
