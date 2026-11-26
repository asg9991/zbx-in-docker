# Feature: laboratorio con tráfico por equipo y mapa navegable

Objetivo: que el lab se vea como un sitio real (varios equipos, proveedores,
PON, bocas, AP) y que el mapa sea impactante y lleve a los datos del equipo.
Branch: `develop`. Delivery: `ask-on-risk`. Runner: `bash scripts/check_all.sh`
+ verificación de frames contra Grafana (`/api/ds/query`).

## Specs

### S1 — Tráfico por equipo (palabras del usuario)
> Mejorar la vista de "Trafico de red". Se ve todo junto, visualmente es algo
> pobre. En los clientes que usan zabbix como Sitio-D y Sitio-A hay graficos de
> proveedores, olt, bocas de los routers y switches, aps, etc. Necesito que se
> vean diferentes equipos y sus graficos

Criterio: el dashboard "Tráfico de Red" tiene un panel por enlace/puerto
(proveedor, núcleo, acceso, PON, AP) con in/out, capacidad y utilización; no
queda ningún panel con `host.filter` global (`/.*/`).

### S2 — Mapa impactante y navegable (palabras del usuario)
> Investiga como mejorar el mapa tambien para que se vea mas impactante y no
> unos cuantos equipitos ahi desparramados. Tambien el mapa tiene que permitir
> direccionar hacia los graficos de trafico (o logs dependiendo el tipo de
> equipo)

Criterio: el mapa agrupa por zonas (Internet/Proveedores, Borde, Núcleo,
Acceso, Servicios), muestra estado y tráfico actual por equipo, y cada nodo
ofrece link a su detalle (tráfico + logs) y al dashboard de tráfico.

### S3 — Tamaño acordado
2 proveedores WAN, 4 PON en la OLT, 8 bocas de switch de acceso, 2 AP con
radios 2.4/5 GHz. Aprobado por el usuario: "El tamaño propuesto esta perfecto".

### S4 — Repo genérico sin datos de cliente
`Sitio-D` y `Sitio-A` se mencionan solo como referencia del usuario: no aparecen
en ningún artefacto. Proveedores = "Proveedor A/B", sin IPs ni hostnames reales.

### S5 — Determinismo y no regresión
`gen_trafico.py --check` determinista; `check_all.sh` TODO OK; los dashboards
existentes siguen respondiendo 200; los mapas se siguen generando; el drill-down
`d/equipo` mantiene `var-host`/`var-hostid`.

### S6 — Un solo origen de datos
Las interfaces (nombre, capacidad, baseline, saturación) viven en
`docker/observability/trafico/lab.yml` y las consumen el generador del
dashboard y el simulador. No hay dos listas de interfaces.

## Tasks

- [x] T1 · inventario + template LLD + simulador (S1, S3, S4, S6) — inline
- [x] T2 · importar template y limpiar items legacy en el lab (S1, S5) — inline
- [x] T3 · `gen_trafico.py` + dashboard generado (S1, S3, S5, S6) — inline
- [x] T4 · fila de tráfico en el drill-down `equipo` (S2) — inline
- [x] T5 · `gen_map.py` v2: zonas, tarjetas, tráfico, links (S2, S5) — inline
- [x] T6 · check_all, MANIFEST y docs (S5) — inline
- [x] T7 · verificación integral contra Grafana/Zabbix (S5) — inline

## Log

### L1 — Pedido original (verbatim)
> Buenas de nuevo, Quiero mejorar el laboratorio local de zbx-in-docker, hacerlo
> que se vea mas acorde a la realidad. Por ejemplo:
> + Mejorar la vista de "Trafico de red". Se ve todo junto, visualmente es algo
> pobre. En los clientes que usan zabbix como Sitio-D y Sitio-A hay graficos de
> proveedores, olt, bocas de los routers y switches, aps, etc. Necesito que se
> vean diferentes equipos y sus graficos
> + Investiga como mejorar el mapa tambien para que se vea mas impactante y no
> unos cuantos equipitos ahi desparramados. Tambien el mapa tiene que permitir
> direccionar hacia los graficos de trafico (o logs dependiendo el tipo de equipo)

### L2 — Alcance acordado
> El tamaño propuesto esta perfecto

### L3 — Diagnóstico medido (2026-11-26)
- `Cliente/red-capacidad.json`: 1 panel timeseries, `host.filter: /.*/`, items
  "Trafico entrada/salida (Mbps)" → 14 series de 7 equipos mezcladas.
- Simulador: 1 par `lab.net.if.in/out` por equipo (sin puertos). 24 items; 5
  equipos en 0.
- `gen_map.py`: columnas por `level`, cajas 120×44, un solo link a `d/equipo`.
- Grafana 13.3.1: el datasource Zabbix acepta `host.filter` regex entre `/.../`;
  con un solo host el frame se llama por item, con varios "host: item".
  `resultFormat: table` no devuelve last value → las tablas de puertos se
  resuelven con paneles, no con tabla.
- Canvas 13.3: texto con `mode: field` y data links por elemento (sin override).

### L4 — Decisiones
- LLD (trapper discovery) en el template en vez de ~100 items a mano: es lo que
  hace un template SNMP real y mantiene el YAML chico.
- El mapa linkea a `d/equipo` (problemas + tráfico + logs) y a
  `d/red-capacidad` (vista global): dos data links por nodo.
- El dashboard de tráfico no usa variables: cada panel filtra host y puerto
  exactos, así el clic desde el mapa no depende de estado de variables.

### L5 — Implementación y verificación (2026-11-26)
- Inventario `docker/observability/trafico/lab.yml`: 13 equipos, 28 interfaces
  no-WiFi, 4 radios, 4 PON. Fuente única del generador y del simulador.
- Template: 3 reglas LLD trapper y 7 prototipos (in/out/util/errores, clientes,
  throughput de radio, ONUs). `configuration.import` necesita `discoveryRules`
  en `rules`; los UUID deben ser v4 (el import rechaza hex arbitrario).
- Simulador: descubre cada 10 min y manda todo en un `zabbix_sender -i`
  (153 valores/tick, un proceso en vez de 110). Se eliminaron los items legacy
  `lab.net.if.in/out` del template y de los hosts.
- Zabbix: 112 items `lab.net.if.*`, 56 triggers (28 × >80 % y >95 %), WiFi y
  PON con datos.
- Dashboard: 37 paneles, cero `host.filter: /.*/`; cada panel filtra host e item
  exactos. KPIs de proveedores, clientes WiFi y ONUs.
- Drill-down `equipo`: fila de tráfico (todas las bocas del equipo) y bargauge
  de utilización, con `group.filter: /.*/` (vacío devolvía cero series).
- Mapa: 13 nodos, 5 zonas, tarjetas con estado + tráfico de entrada (Infinity
  `item.get` + `$sum` en JSONata), 2 links por nodo. `mapa-lab-core`: 5 nodos,
  3 zonas.
- Verificado: frames por panel (proveedor 1, enlaces 2, PON 4, WiFi 4),
  `check_all.sh` **TODO OK**, `docker compose config` OK, sin errores del
  sender.
- Hallazgo operativo documentado: el plugin de Zabbix cachea items 1 h; tras
  un alta o LLD hay que reiniciar Grafana (se hizo) o esperar.
- Pendiente/no verificado: aspecto visual final (no hay renderer para captura);
  commit y push **no** se hicieron (no fueron pedidos en este turno).
