# Observabilidad híbrida (lab)

Implementación de laboratorio del [ADR 0001](../../docs/adr/0001-observabilidad-hibrida-loki-grafana.md):
Loki para logs, Grafana para presentación, Zabbix sigue siendo el sistema de
registro de métricas y el único motor de alertas.

```
equipo de red ──syslog──▶ rsyslog ──archivo──▶ Alloy ──▶ Loki ──▶ Grafana
```

## Cómo se levanta

Override opcional: el stack Zabbix-only sigue funcionando sin esto.

```bash
cd docker
docker compose -f docker-compose.yml -f docker-compose.lab.yml \
  -f docker-compose.observability.yml --profile observability up -d
```

En un sitio **no** se usa `docker-compose.lab.yml`; se agregan los overrides de
`client/` (TLS y set de dashboards). Ver `docs/alta-observabilidad-sitio.md`.

## Requisitos previos (una vez por sitio)

Variables nuevas en `.env` (ver `.env.example`): `SITE`, `LOKI_RETENTION`,
`LOKI_INGESTION_RATE_MB`, `LOKI_INGESTION_BURST_MB`, `LOKI_MAX_BACKLOG`,
`SYSLOG_BIND_IP`, `SYSLOG_PORT`, `RSYSLOG_RETENTION_DAYS`, `GF_ADMIN_PASSWORD`,
`GF_ZABBIX_USER`, `GF_ZABBIX_PASSWORD`, `GF_READ_TOKEN`.

`LOKI_MAX_BACKLOG` es el límite **absoluto** de antigüedad de una línea (192 h
permite la siembra de 6 días del lab). No es la ventana de drenaje tras una
caída: esa es `ingester.max_chunk_age / 2` (1 h por defecto).

`GF_READ_TOKEN` es un token de **service account con rol `Viewer`**, no la
cuenta admin: lo usan `digest.py`, `preguntar.py` y `check_all.sh` para leer
logs y dashboards. Se crea una vez por sitio:

```bash
# con la cuenta admin de Grafana (una sola vez)
curl -u admin:"$GF_ADMIN_PASSWORD" -H 'Content-Type: application/json' \
  -d '{"name":"digest-reader","role":"Viewer"}' \
  http://127.0.0.1/grafana/api/serviceaccounts
# tomar el id de la respuesta y crear el token:
curl -u admin:"$GF_ADMIN_PASSWORD" -H 'Content-Type: application/json' \
  -d '{"name":"digest"}' \
  http://127.0.0.1/grafana/api/serviceaccounts/<id>/tokens
# el campo "key" de la respuesta va en GF_READ_TOKEN del .env (no se versiona)
```

Directorios de datos y dueño: cada imagen corre con su propio UID y no puede
escribir un directorio creado por root.

```bash
D=/opt/monitoring/data   # DATA_DIR del sitio
mkdir -p "$D"/{loki,grafana,rsyslog,alloy}
chown -R 10001:10001 "$D/loki"     # loki
chown -R 472:0      "$D/grafana"   # grafana
chown -R 101:102    "$D/rsyslog"   # rsyslog (uid syslog del contenedor)
# alloy corre como root (imagen sin usuario propio) y escribe su WAL ahí.
```

Usuario Zabbix de solo lectura para el datasource: crearlo en el sitio con
permisos mínimos (rol `User role`) y cargar su contraseña en
`GF_ZABBIX_PASSWORD`. Sin esto, el datasource Zabbix responde error de
autenticación.

Además hace falta un **token de API** de ese mismo usuario para el datasource
`Zabbix API` (plugin Infinity), que es el que permite armar tablas en español
con `problem.get`/`trigger.get`:

```bash
# como Admin, con la API de Zabbix:
# 1) token.create {userid: <grafana-ro>, name: "grafana-infinity", status: 0}
# 2) token.generate [<tokenid>]  -> devuelve el token una sola vez
# 3) cargarlo en ZBX_API_TOKEN del .env del sitio
```

El token es de solo lectura (mismo usuario y rol) y no se versiona.

## Qué se verificó en el lab

| Prueba | Resultado |
| --- | --- |
| `docker compose config` | válido |
| Syslog UDP y TCP a `127.0.0.1:1514` | archivo diario en `DATA_DIR/rsyslog` |
| Parseo y etiquetas en Loki (`job`, `host`, `facility`, `severity`, `site`) | correcto |
| Logs de contenedor del stack | llegan con `job="docker"` |
| Loki caído 15 s + 5 líneas | 5/5 recuperadas al volver, sin pérdida ni duplicado |
| WAL de Alloy habilitado | entrada durable al llegar al colector (no al enviarse) |
| Datasource Loki en Grafana | `Data source successfully connected` |
| Dashboard `lab-hybrid` | provisionado; panel Loki devuelve datos |
| Datasource Zabbix | OK con usuario `grafana-ro` (read-only, rol User role) |
| Datasource Zabbix API (Infinity) | health OK; tabla de problemas en español con `trigger.get` |
| Grafana por nginx en `/grafana/` | health 200, login 200, dashboard 200 |

## Gotchas verificados

- **Docker no publica puertos de un contenedor en una red `internal`.** Por
  eso rsyslog va en `frontend`: es el único servicio que debe escuchar desde
  afuera.
- **`loki.source.file` con un glob sin coincidencias al arrancar no
  reintenta**: la fuente se descarta y queda ciega. Se usa `local.file_match`,
  que re-evalúa cada 10 s.
- **El volumen de Grafana tapa el plugin horneado.** El plugin se instala en
  `/opt/grafana-plugins` (`GF_PATHS_PLUGINS`), no en `/var/lib/grafana`.
- **Loki rechaza timestamps futuros.** Un equipo con reloj adelantado pierde
  sus logs ("timestamp too new"). NTP en los equipos de origen no es opcional.
- **El tope de ingesta limita el drenaje del buffer.** Tras un corte, Alloy
  empuja el atraso en ráfaga; con `ingestion_rate_mb` demasiado bajo el atraso
  no drena. Dimensionarlo con el volumen real del sitio.
- **La ventana de drenaje es ~1 h, no la retención.** Loki acepta entradas
  desordenadas solo dentro de `ingester.max_chunk_age / 2` (1 h con el default
  de 2 h). Una caída más larga termina en 400 `entry too far behind` y Alloy
  descarta el lote. El archivo de rsyslog de 7 días sirve para inspección, no
  para drenar a Loki.
- **UDP puede perder en ráfaga** antes de llegar al proceso. Usar TCP donde el
  equipo lo soporte; subir `net.core.rmem_max` en el host.
- **El `:ro` del socket de Docker no limita la API**, solo el filesystem:
  Alloy puede hablar con el daemon. Es una frontera de confianza deliberada;
  si molesta, poner un socket proxy delante.
- **El WAL de Alloy exige `--stability.level=experimental`** en v1.22.0. Si se
  quita, el buffer de archivo sigue cubriendo caídas de Alloy/Loki; solo se
  pierde la ventana de crash sucio.
- **`syslog_tag` no es etiqueta**: en Linux puede llevar el PID y dispara la
  cardinalidad. Va en el texto de la línea.

## Dos niveles de presentación (ADR D9)

| Carpeta | Para quién | Contenido |
| --- | --- | --- |
| **Cliente** → *Estado de la Red* | Cliente y gerencia | Semáforos por servicio crítico (OK / Degradado / Crítico) y salud de la red: problemas graves, avisos y equipos caídos; tabla de problemas con antigüedad; eventos por gravedad (24 h) y últimos avisos. Sin selector de tiempo |
| **Cliente** → *Tráfico de Red* | Cliente | Hub resumido: una tarjeta por dominio (proveedores, nodos y enlaces, VLAN por nodo, acceso, servidores y voz, PON/OLT, WiFi) con utilización y link al detalle. Los detalles `trafico-*` muestran un panel por enlace con in/out y umbrales sobre la capacidad contratada, y vuelven al hub |
| **Cliente** → *Capacidades* | Cliente | Estado actual (gauges) y tendencia de 6 h de CPU, memoria y disco por equipo, con umbrales 70/85 % |
| **Tecnico** → *Logs* | Técnicos | Logs por fuente para análisis: equipos (syslog), firewall, red (switch/AP/OLT) y contenedores del stack; variable `Equipo` y panel filtrado |
| **Tecnico** → *Problemas* | Técnicos | Tablas separadas por gravedad (Alta/Desastre y Media/Aviso) |
| **Tecnico** → *Eventos* | Técnicos | Qué está pasando (eventos por severidad y logs) y si el monitoreo lo está viendo (items sin datos, equipos sin respuesta, cola de Zabbix) |
| **Tecnico** → *General* | Técnicos | Mapa completo del sitio generado desde `maps/*.yml`, con iconos y color por estado (ver `docs/mapas-red.md`) |
| **Tecnico** → *Geomap* | Técnicos | Equipos ubicados en el mapa con las coordenadas del inventario de Zabbix; color por severidad del problema activo y clic al detalle del equipo |
| **Tecnico** → *Servidores* | Técnicos | Recorte del núcleo y los servidores que atiende |
| **Tecnico** → *Equipo* | Drill-down | Problemas, tráfico por interfaz y logs de un equipo (se llega desde el mapa) |

Criterio de elección de paneles y alternativas de visualización (colores por
tipo de equipo, stat/gauge/timeseries): `docs/visualizacion-grafana.md`.

El dashboard de cliente no nombra componentes ni consultas: son los semáforos
de negocio, una lista de problemas en lenguaje llano y los eventos recientes.
Lo avanzado vive en la carpeta **Tecnico** (*Eventos*, *Problemas*,
*Logs*).

### Acceso por sitio

Cliente y técnico pueden ver ambas carpetas: no se restringe. Lo que se
cuida es que la vista de servicio sea la puerta de entrada y quede a un clic
de la técnica. Restringir `Tecnico` con permisos de carpeta es una opción por
sitio, no un requisito.

1. Crear los usuarios necesarios en Grafana (el cliente con rol `Viewer`).
2. `GRAFANA_ROOT_URL` con el nombre real del sitio.

## Acceso en el lab

- URL: `http://127.0.0.1/grafana/` (sale por nginx, no publica puerto propio).
- Usuario admin: `admin`, contraseña en `GF_ADMIN_PASSWORD` del `.env` del sitio.
- Vista cliente: `/d/estado-servicio`.
- Vista técnica: `/d/tecnico-observabilidad`.
- Explore: `{job="syslog"}` para equipos, `{job="docker"}` para el stack.

## Pendiente

- Criterio de aceptación 9 completo del ADR (corte de 15 min) y D24.
- Drill de restauración de Grafana probado (el respaldo ya es consistente:
  `sudo scripts/backup_observability.sh`).
- En un cliente: usuario Zabbix de solo lectura propio, service account de
  Grafana (`GF_READ_TOKEN`), `GRAFANA_ROOT_URL` con el nombre real del sitio y
  el set del sitio en `client/docker/observability/` (`check_site.sh`).

## Navegación

Todos los dashboards llevan el mismo menú **Navegación** (desplegable armado por
la etiqueta `nav`). Para que un dashboard aparezca, alcanza con ponerle esa
etiqueta; para normalizar todo:

```bash
python3 scripts/nav_links.py          # aplica
python3 scripts/nav_links.py --check  # verifica
```

## Inventario de red (tráfico por boca)

`docker/observability/trafico/<slug>.yml` (lab) o
`client/docker/observability/trafico/<sitio>.yml` (sitio) es la fuente única de
los enlaces: nombre de la boca, capacidad, rol, tráfico base y ventana de
saturación.

- `scripts/gen_trafico.py` genera el dashboard (un panel por enlace). `--check`
  está en `check_all.sh`.
- El simulador (`docker/simulator/sender.py`) lee el mismo archivo y publica
  los items por LLD: `lab.if.discovery`, `lab.wifi.discovery` y
  `lab.pon.discovery` (ver `templates/template_lab_simulado.yaml`).
- Agregar un equipo o una boca: editar el inventario, reimportar el template
  (`scripts/bootstrap_lab_sim.py`), reiniciar el simulador y **reiniciar
  Grafana** (o esperar 1 h): el plugin de Zabbix cachea el catálogo de items
  (`cacheTTL: 1h`) y, si no, los items nuevos no aparecen en los paneles.
- En un cliente real el inventario se completa con lo que existe; el simulador
  no se usa. Si los ítems reales no son `Trafico entrada ... (Mbps)`, cada boca
  declara `item_in`/`item_out` con el nombre exacto y `unit: bps` cuando la
  unidad es bits/s (la capacidad sigue en Mbps). Un nodo sin host en Zabbix va
  en el mapa con `hostless: true` (ver `docs/mapas-red.md`).

## Set de dashboards por sitio

Dos sets, unidos por el provisioning de Grafana:

- **Genérico** (`docker/observability/grafana/dashboards/`): dashboards
  site-agnostic que llegan por merge. Carpetas `Cliente/` y `Tecnico/`.
- **Del sitio** (lab: `docker/observability/grafana/dashboards-lab/`; cliente:
  `client/docker/observability/grafana/dashboards/`): los generados
  (`estado-servicio`, `red-capacidad`, `trafico-*`, `mapa-*`, `mapa-geo`).

El compose monta el genérico en `/var/lib/grafana/dashboards` y el del sitio en
`/var/lib/grafana/dashboards-site`; `provisioning/dashboards/dashboards.yml`
declara un provider por set. El lab usa `dashboards-lab/`; un cliente lo
reemplaza con un override en `client/` (ver `docs/alta-observabilidad-sitio.md`).

- La **carpeta** define dónde se provisiona; la **etiqueta** define el menú:
  `nav` + `cliente`, `tecnico` o `mapa`.
- Un cliente sin mapas: no genera los `mapa-*.json` en su set.
- Un cliente sin servicios de negocio definidos: no usa `servicios.yml` (su
  *Estado de la Red* muestra solo la salud de la red).
- Los generadores son por sitio (`gen_map.py`, `gen_trafico.py`,
  `gen_servicios.py`) y aceptan `--salida`/`--inventario`/`--mapas`.

Verificación: `bash scripts/check_all.sh` (lab/público) o
`bash scripts/check_site.sh` (cliente; `check_all` delega si existe `client/`).
