# cm-publicador by Grok

Publica en Instagram y Facebook, a la hora del plan, solo las piezas que el dueño marcó como aprobadas en una planilla de Google Sheets. El arte sale de una carpeta de Drive, se sube a un hosting público y Meta lo descarga desde ahí. Corre en GitHub Actions.

Es el publicador de Lucas Capdevila, reescrito para más de una marca: sumar una marca es un bloque de configuración y secrets, sin cambiar código. Grok (la API de xAI) puede revisar copys antes de aprobar y resumir las métricas de la semana. No aprueba ni publica nada.

## English summary

cm-publicador by Grok reads a content calendar in Google Sheets and publishes to Instagram and Facebook through Meta's official Graph API. A row goes out only when the owner has marked it approved, at the planned local time, with files taken from Drive and uploaded to public hosting. It runs on GitHub Actions every 30 minutes, retries a failed network up to 3 times, marks the row overdue after a 3-hour window, and a daily job writes Instagram metrics back to the sheet (cuts at 1, 3 and 7 days; stories on the first run that still sees them). Brands are configuration plus secrets. An optional Grok pass can suggest copy before approval and write a weekly metrics summary. It never approves a row and never publishes anything the owner did not approve.

## Cómo decide

Una fila sale solo si se cumple todo esto:

1. La columna **Aprobado** dice exactamente `Aprobado` (se ignoran espacios alrededor; `aprobado` o `Aprobado con cambios` no alcanzan). El texto se cambia con `valor_aprobado`.
2. La columna **Estado** es uno de `estados_publicables`. En el ejemplo: `Generado (a revisar)` o `Aprobado`. Un `Borrador` frena la fila.
3. Hay un link a una carpeta de Drive y esa carpeta tiene los archivos.
4. Ya llegó la fecha y la hora, y no pasaron más de `ventana_horas` (3 en el ejemplo).
5. A esa red todavía le falta el ID. Si Instagram salió y Facebook no, la corrida siguiente intenta solo Facebook.
6. El log no dice que ya se usaron `max_intentos` (3) y nadie dejó la fila tomada (`Publicando …` de hace menos de `lock_minutos`, 30).

Si la ventana se cierra y todavía quedaban intentos, el log pasa a **Vencido** y no se publica sola. Si los 3 intentos ya se gastaron, se queda en **Error** y no se reescribe como Vencido: el detalle del fallo queda en la celda.

Una celda **Redes** que contiene alguno de `omitir_si_contiene` (por defecto `colab`) no se publica. Sirve para piezas que sube otro sistema. El match es un substring, sin importar mayúsculas: `colaboración` también coincide. Para apagarlo, dejá la lista vacía.

La fecha es día/mes. El año es el `anio` de la pestaña, no el de la celda. Una pestaña de enero tiene que decir el año nuevo.

## Qué publica

| Formato (columna Formato, o la palabra en Redes) | Instagram | Facebook |
| --- | --- | --- |
| Carrusel | placas en orden `_P1`, `_P2`… o `placa 1` | post con varias fotos |
| Foto, Imagen, o cualquier otro texto | la primera imagen | una foto |
| Reel | reel con el video de la carpeta | reel |
| Historia, o Redes que digan `historia` | historia | historia de la página (hace falta una imagen) |

`IG`, `FB` e `IG+FB` salen de la columna Redes. Una red que falla no frena a la otra.

## Qué escribe

En la misma fila: ID de Instagram, ID de Facebook, fecha y hora en **Publicado**, links, y el **Log**.

| Log | Cuándo |
| --- | --- |
| `Publicando AAAA-MM-DD HH:MM (intento n)` | tomó la fila; si el proceso muere, la suelta a los 30 minutos |
| `OK …` | salieron todas las redes pedidas; Estado pasa a `Publicado` |
| `Error (intento n) …` | falló al menos una red; se reintenta solo la que no tiene ID |
| `Error de configuración …` | faltan token o IDs de esa marca; no gasta un intento |
| `Vencido …` | se pasó la ventana y todavía había intentos |

El token de la página no se escribe en el log. Los mensajes de error de este script lo recortan si la API lo devolviera.

## Plantilla de la planilla

Primera fila, con estos nombres. El orden da igual: se leen por encabezado. Pilar, Gancho y Sugerencia Grok pueden no estar.

```
Fecha    Hora    Redes    Formato    Pilar    Pieza    Gancho    Copy IG    Copy FB    Estado    Drive    Aprobado    ID Instagram    ID Facebook    Publicado    Link    Log    Sugerencia Grok
```

Ejemplo de fila: `02/12`, `11:00`, `IG+FB`, `Foto`, estado `Aprobado`, link `https://drive.google.com/drive/folders/…`, columna Aprobado en `Aprobado`. Las cuatro últimas las llena el script.

La pestaña de métricas se llama **Resultados** (o `pestana_resultados`). Si no existe, el job diario la crea. Cortes: `1d` (24 h), `3d` (72 h), `7d` (168 h). Si el job llega tarde, escribe solo el corte más reciente que corresponda, no los que se salteó. Una historia se anota `24h` la primera vez que la API todavía la devuelve.

`ejemplos/ejemplo.csv` es una planilla chica para probar la decisión sin credenciales.

## Setup

Hace falta Python 3.11 o más nuevo.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp config.example.json config.json
```

`config.json` está en `.gitignore`. En GitHub Actions, si no commiteás uno, se usa `config.example.json` para zona horaria, columnas, ventana y flags. Los secretos no van en ese archivo.

### 1. App de Meta

- Cada cuenta de Instagram en modo profesional, vinculada a su página de Facebook. Quien opera el script tiene que poder administrar esas páginas.
- Crear una app tipo Business en [developers.facebook.com](https://developers.facebook.com/) y sumar **Instagram** (API con inicio de sesión de Facebook) y **Facebook Login for Business**.
- Permisos que este flujo usa para publicar y leer insights: `instagram_basic`, `instagram_content_publish`, `instagram_manage_insights`, `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `read_insights`, `business_management`. Meta los renombra: contrastalos con la documentación vigente de la Graph API antes de emitir el token.
- En el Explorador de la Graph API, un token de usuario con esos permisos se cambia por uno de larga duración. `GET /me/accounts` devuelve el token de cada página (deja de servir si cambia la contraseña o se quitan permisos) y el ID de la página.
- `GET /{page-id}?fields=instagram_business_account` devuelve el ID de usuario de Instagram.

El script no renueva tokens.

### 2. Cuenta de servicio de Google

- En Google Cloud, una cuenta de servicio con las APIs de Sheets y Drive habilitadas. Descargá el JSON.
- Compartí cada planilla con el mail de esa cuenta como **Editor**, y la carpeta de Drive de los archivos como **Lector**.

El secreto `GOOGLE_SERVICE_ACCOUNT_JSON` es ese JSON entero, en una sola línea.

### 3. Hosting público

Meta baja el archivo desde una URL. Un link de Drive no le sirve. El código sube a Supabase Storage:

- Creá un bucket público (en el ejemplo se llama `cm-media`; el nombre es `bucket` en la config).
- Guardá la URL del proyecto (`SUPABASE_URL`) y la service role key (`SUPABASE_SERVICE_KEY`). La clave service role salta las reglas del bucket: va solo en un secret.

Quien tenga la URL pública puede descargar el archivo mientras siga en el bucket.

### 4. Planilla

- Una pestaña por mes, con la fila de encabezados de arriba.
- En la config, `pestanas` lleva el nombre y el año: `{"nombre": "Programación", "anio": 2026}`.
- El link de Drive tiene que ser de una carpeta (`/folders/…`).

### 5. Marcas y secrets

En GitHub Actions las marcas viven en el secret `CM_MARCAS`, un JSON como `ejemplos/cm-marcas.example.json`. Si esa variable está definida, reemplaza la lista `marcas` del archivo. Sumar una marca no toca el workflow.

En la máquina, sin ese secret, se usa `marcas` de `config.json`. Cada secreto puede ser el valor o una referencia `${NOMBRE_DE_VARIABLE}`. Si la variable no está, el campo queda vacío: el nombre no se manda como si fuera un token.

Secrets del workflow:

| Secret | Para qué |
| --- | --- |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | cuenta de servicio |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | hosting |
| `CM_MARCAS` | una entrada por marca: planilla, token de página, ID de página, ID de Instagram, pestañas |
| `ALERTAS_WEBHOOK_URL` | opcional |
| `XAI_API_KEY` | opcional, solo si Grok está prendido |

### 6. GitHub Actions

Hay tres workflows:

- **Publicar**, cron `7,37 * * * *`: cada 30 minutos, en el minuto 7 y el 37. GitHub evalúa el cron en UTC. En zonas con diferencia de horas enteras, el minuto local es el mismo. El job programado no corre hasta que la variable de repositorio `PUBLICAR_ACTIVO` vale `si`.
- **Métricas**, cron `17 2 * * *`: todos los días a las 02:17 UTC. Con `America/Argentina/Buenos_Aires` (UTC−3, sin horario de verano) son las 23:17. Si cambiás de zona, mové esa hora.
- **Tests**, en cada push y pull request.

Disparar **Publicar** a mano abre con dry-run prendido. El checkbox de revisar pide sugerencias a Grok y no publica.

### 7. Primera corrida

1. Cargá los secrets. Dejá `PUBLICAR_ACTIVO` sin definir.
2. Corré el workflow a mano con dry-run y leé qué fila dice que publicaría.
3. Una fila de prueba, mirando que el encuadre (por ejemplo un carrusel 4:5) sea el del archivo: el script no recorta imágenes.
4. Recién ahí poné `PUBLICAR_ACTIVO` en `si`.

## Sumar una marca

1. Agregá un objeto al JSON de `CM_MARCAS` (o a `marcas` en `config.json` si corrés en local). Otro `id`, otra planilla, otros token e IDs, sus pestañas y, si hace falta, su `timezone`.
2. Creá la planilla con los encabezados y compartila, junto con la carpeta de Drive, con la cuenta de servicio.
3. No hace falta editar Python ni los workflows.

## Alertas

Con `alertas.habilitadas` en true y `ALERTAS_WEBHOOK_URL` en una URL `http` o `https`, un POST JSON avisa cuando una fila queda en **Error** o pasa a **Vencido**. El cuerpo trae `text` y `content` para que lo muestren un incoming webhook de Slack o uno de Discord, más `evento`, `marca`, `fila`, `pieza` y `detalle`.

Si el webhook no responde, la corrida sigue: la planilla ya quedó escrita. En dry-run no se avisa. Un error de configuración (falta el token) avisa en cada corrida y no consume los 3 intentos, para no dar por perdida una fila por un secret mal cargado.

Sin el flag, igual se imprime una línea `!` en el log de Actions. El webhook no se llama.

## Grok

Apagado por defecto. Se prende con las dos cosas: el flag y la clave.

- Flag: `grok.habilitado` en la config, o la variable `GROK_HABILITADO=si`. `GROK_HABILITADO=no` lo apaga aunque la config diga que sí.
- Clave: `XAI_API_KEY`.

Sin la clave no llama a la API y la publicación sigue. El modelo por defecto es `grok-4.7` y la base `https://api.x.ai/v1` (las dos se cambian en la config). El pedido va a `POST /v1/responses` con `store: false`, para no dejar el copy guardado del lado de xAI. Conviene leer igual la política de retención vigente.

Qué hace, y nada más:

- **Copys.** En la corrida de publicar, o con `python publicar.py --revisar`, mira filas que todavía no están aprobadas, tienen copy y tienen la columna Sugerencia Grok vacía. Escribe solo esa columna: observación, copy sugerido y hashtags. No inventa precios ni datos que no estén en el original. No modifica Copy, Aprobado ni Estado.
- **Métricas.** Una vez por semana calendario y por marca, si hay números de los últimos 7 días, agrega una fila en Resultados con Corte `resumen`, Origen `Grok` y el texto en Nota. Usa solo cifras que ya están en la planilla.

La decisión de publicar no consulta a Grok. Un dry-run no llama a la API.

## Probar en local

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
python publicar.py --csv ejemplos --ahora "2026-12-02 12:35"
```

Esa corrida, con el reloj fijo del ejemplo, imprime esto y no toca ninguna red:

```
→ ejemplo 02/12 11:00 En ventana: publicar en fb, ig (imagen)
  · ejemplo 02/12 11:00 Sin aprobación: dueño: sin respuesta
  · ejemplo 02/12 08:00 Vencida: fuera de ventana
  · ejemplo 03/12 10:00 Futura: programado 03/12 10:00
  · ejemplo 02/12 12:00 Colab: omitida: la celda Redes contiene 'colab'
→ ejemplo 02/12 12:10 Solo facebook: publicar en fb (imagen)
  · ejemplo 02/12 12:20 Borrador: estado interno: Borrador
→ ejemplo 02/12 12:00 Historia del día: publicar en fb, ig (historia)
```

El CSV no publica y no escribe. `--ahora` solo se acepta con `--dry-run`, `--csv` o `--revisar`, para no publicar con un reloj falso. `--dry-run` con las credenciales de Google lee la planilla y no escribe, no sube archivos y no llama a Meta.

Los tests cubren la selección de filas, la ventana y los vencidos, el reintento por red, las métricas (cortes, historias, cruce con el plan) y que una fila sin aprobación no llegue a Meta. Mocks: no hay llamadas reales a Meta, Google ni xAI.

## Limitaciones

- Solo Instagram y Facebook, por la Graph API oficial. No publica en TikTok, LinkedIn, X ni Threads, y las métricas son solo de Instagram.
- El cron es cada 30 minutos, no cada 10. Entre la hora del plan y la corrida pueden pasar unos 30 minutos, más la demora de Actions. Sigue siendo válido mientras no se superen las 3 horas. Si Actions no corre en toda esa ventana, la fila queda Vencida y hay que publicarla a mano.
- Los 3 reintentos son de la fila, a lo largo de las corridas, no un bucle dentro del mismo proceso. El contador es compartido: Instagram y Facebook gastan los mismos intentos. La red que ya tiene ID no se vuelve a publicar.
- Si el proceso muere después de escribir `Publicando`, la fila queda tomada 30 minutos, aunque la ventana ya se haya cerrado.
- Agotar los 3 intentos deja la fila en Error. No se reescribe como Vencido.
- El script no recorta ni reencuadra. Un carrusel que se ve mal es un archivo mal exportado.
- Las historias por API piden cuenta profesional de Instagram vinculada a la página. Si Meta las rechaza, el log queda en Error.
- Meta limita cuántos posteos puede hacer una cuenta por la API en 24 horas (la documentación citó 50 y también 100; un carrusel cuenta como uno). Este script no lleva esa cuenta.
- Un video espera hasta 10 minutos a que el contenedor quede listo. Si no, es un Error y se reintenta.
- La versión de Graph del ejemplo es `v26.0`. Tiene que ser una versión que la app pueda llamar. Si Meta la retiró, se cambia `graph_version`.
- El hosting implementado es Supabase. La URL queda pública.
- Una sola zona horaria por defecto (`America/Argentina/Buenos_Aires` en el ejemplo). Otra marca puede traer su `timezone`. El cron de métricas hay que moverlo a mano si la zona cambia: GitHub no lee la config para eso.
- Las historias duran 24 horas y el job de métricas es diario. Una historia que aparece y se va entre dos corridas no se anota. Los cortes 1d/3d/7d que el job no llegó a ver no se completan después.
- Grok se equivoca, gasta tokens y no ve la pieza, solo el texto. La fila `resumen` no es un posteo.
- El script no renueva el token de la página.
- El repositorio no trae datos de clientes. `tests/test_arbol.py` puede revisar que siga así: poné en `CM_TERMINOS_PROHIBIDOS` (separados por coma) los nombres, IDs y secrets que nunca tienen que aparecer.

## Licencia

MIT, Copyright (c) 2026 Lucas Capdevila. Ver `LICENSE`.
