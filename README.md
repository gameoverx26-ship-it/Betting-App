# Observatorio deportivo

Aplicación Django para consultar resultados, publicar pronósticos deportivos verificables y revisar su historial. El catálogo incluye Premier League (PL), La Liga (PD), Bundesliga (BL1), Serie A (SA), Ligue 1 (FL1), NBA, individuales ATP 250 y WTT. Al comenzar todas las competiciones están pendientes de validación.

## Piloto local

Requiere Python 3.12. Desde la raíz del repositorio:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export APP_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Guarda el secreto de forma persistente en el gestor de secretos del servicio. Configura `SUBSCRIPTION_PRICE` con la tarifa y moneda aprobadas. El sitio muestra una indicación de precio pendiente mientras falta esa configuración.

Abre la [vista pública](http://localhost:8000/), el [panel de suscripción](http://localhost:8000/panel/) o la [administración](http://localhost:8000/admin/). En **Usuarios**, asigna el permiso **Consultar informes de suscripción** al abonado o a su grupo. El alta de suscripciones es manual. Los superusuarios tienen acceso al formulario de [operaciones de datos](http://localhost:8000/operations/). Las vistas consultan `/api/public/` y `/api/reports/` en el servidor.

## Importación

Para fútbol, configura una credencial nueva en `FOOTBALL_DATA_TOKEN`. Obtén el calendario mediante `python manage.py sports football PL 2025`. El segundo argumento identifica el año inicial de la temporada. Las capturas de red reciben la hora real de importación.

Para baloncesto, tenis y tenis de mesa, configura `SPORTRADAR_API_KEY`, `SPORTRADAR_ACCESS` (trial o production) y el ID de competición autorizado en `SPORTRADAR_NBA_ID`, `SPORTRADAR_ATP250_ID` o `SPORTRADAR_WTT_ID`. Verifica con el proveedor el torneo, la modalidad individual, el histórico y el derecho de redistribución. Ejecuta `python manage.py sports sportradar WTT sr:season:NNNN` sustituyendo el identificador por el de la temporada contratada. El adaptador verifica la competición de cada encuentro y descarga los resúmenes por páginas. Los emparejamientos todavía sin participantes identificados se incorporan en una actualización posterior.

Referencias de los proveedores: [football-data.org](https://docs.football-data.org/general/v4/match.html), [baloncesto](https://developer.sportradar.com/basketball/reference/global-basketball-season-summaries), [tenis](https://developer.sportradar.com/tennis/reference/season-summaries) y [tenis de mesa](https://developer.sportradar.com/table-tennis/reference/season-summaries).

También se pueden cargar exportaciones JSON de resultados autorizados. Usa un ID de partido común en la importación del proveedor y en el acta oficial. Conserva los IDs estables de los participantes al homologar las fuentes. Ejemplo ficticio:

```json
[{"id":"demo-1","home_id":"team-a","away_id":"team-b","home":"Norte","away":"Sur","start":"2025-04-01T18:00:00Z","ended":"2025-04-01T19:55:00Z","status":"final","score":[0,0],"parts":[]}]
```

```bash
python manage.py sports import PL licensed partidos.json
python manage.py sports import PL official actas.json
python manage.py sports import PL correction correccion.json --reason "Acta revisada, referencia 123"
```

Cada carga se confirma en una sola transacción. `captured` representa la hora documentada de captura original de una exportación. Si falta, se utiliza la hora actual. La hora de incorporación al sistema siempre se registra por separado. Un marcador pendiente se expresa con `null`. Estados admitidos: scheduled, live, postponed, cancelled, final, incomplete, retired y walkover. En NBA los cuatro primeros pares de `parts` corresponden a los cuartos y los siguientes a prórrogas. En ATP y WTT representan respectivamente sets y juegos. Una discrepancia de ganador deja el marcador público pendiente hasta su resolución. El administrador puede consultar todas las versiones.

## Activación y pronósticos

1. En la administración, documenta en la competición la referencia de licencia. En ATP y WTT, registra el torneo individual validado. Importa las actas del organizador con la hora real de finalización y las observaciones independientes del proveedor.
2. Prepara un manifiesto JSON con `start` (inicio UTC de la ventana), `official_ids` (lista completa de IDs oficiales de encuentros completados durante 28 días) y `reference` (identificación del calendario oficial). Ejecuta `python manage.py sports activate PL manifiesto.json`. La validación exige actividad en las cuatro semanas, correspondencia del listado, ganadores conciliados y resultado correcto disponible en 24 horas para al menos el 99 %. El piloto PL precede a las otras activaciones. Un torneo corto necesita datos que satisfagan ese mismo criterio para activarse.
3. Ejecuta `python manage.py sports evaluate PL`. El reparto cronológico aproximado es 60/20/20. El sistema exige al menos 100 encuentros finalizados, 20 observaciones previas por pronóstico evaluado y 10 ejemplos evaluables en cada tramo de validación y prueba. Solo usa revisiones que ya estaban registradas antes del inicio pronosticado. Una importación retrospectiva por sí sola aporta estadísticas descriptivas. La validación selecciona el suavizado de Poisson o el factor de actualización Elo. La prueba reservada compara la configuración elegida con frecuencias suavizadas por competición.
4. Usa `python manage.py sports publish PL ID_DEL_PARTIDO` antes del inicio. El sistema exige competición activa y evaluación aprobada. El registro público conserva la hora, el encuentro original, el corte de datos, la versión y las probabilidades. La cobertura publicada divide pronósticos evaluables por encuentros finalizados evaluables. Los casos pendientes siguen en el historial.

En el formulario administrativo, `football` y `sportradar` reciben un objeto con `season`, `import` recibe `source` y `rows`, `correction` recibe `rows` y `reason`, `activate` recibe el manifiesto, `evaluate` recibe un objeto vacío y `publish` recibe el ID canónico en `id`.

## Operación privada y recuperación

Revoca la clave antigua **en la cuenta del proveedor** y genera una nueva antes de hacer importaciones reales. Las versiones históricas de Git pueden contener la anterior. Configura la visibilidad privada y los permisos de colaboradores en el alojamiento del repositorio. Protege las copias y firmas con controles de acceso independientes.

Para PostgreSQL, usa las variables estándar `PGDATABASE`, `PGHOST`, `PGPORT`, `PGUSER` y el mecanismo de autenticación del servidor. Ejecuta las migraciones sobre esa base. En producción sirve `observatorio.wsgi:application` con un servidor WSGI tras HTTPS, configura `APP_HOSTS` y `HTTPS_ONLY=1`, ejecuta `collectstatic` y sirve únicamente los archivos estáticos recopilados. Protege los intentos de inicio de sesión con límites en el proxy. Configura TLS con el esquema original disponible para Django.

Genera una clave independiente en `AUDIT_SIGNING_KEY`. Ejecuta `ops/daily-audit` diariamente después de medianoche UTC, con el entorno del servicio cargado, el directorio de trabajo en la raíz del proyecto y `AUDIT_DIRECTORY` apuntando a un directorio privado existente. El proceso guarda una firma HMAC-SHA256 por día cerrado sobre revisiones, pronósticos, evaluaciones y actividad administrativa. Archiva los resúmenes en almacenamiento con versiones y acceso independiente. Para comprobar uno contra la base restaurada usa `python manage.py sports verify ruta/AAAA-MM-DD.json`.

```bash
python manage.py backup /directorio/privado/piloto.backup
```

Para ensayar una restauración SQLite, copia ese archivo a una ruta nueva, apunta `SQLITE_PATH` a ella y comprueba una firma histórica. Para PostgreSQL, crea una base vacía separada y ejecuta `pg_restore --exit-on-error -d BASE_DE_ENSAYO /directorio/privado/piloto.backup`. Apunta el servicio de ensayo a la copia y verifica las firmas y los informes.

Ejecuta las pruebas con `python manage.py test`. Usan datos sintéticos y no requieren servicios deportivos externos.
