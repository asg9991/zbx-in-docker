# Ajustes de observabilidad del lab (2026-12-03)

Objetivo: corregir KPIs que muestran "Sin datos", dejar el dashboard de Logs
como herramienta de análisis por fuente, y que el lab tenga datos en todas las
vistas de eventos.

Branch: `develop`.

## Specs

S1. Estado de la Red: "Equipos caidos" debe mostrar `0` si no hay equipos
caídos, o el número exacto.

S2. Renombrar el dashboard "Eventos y Salud" a "Eventos". "Equipos sin
respuesta" debe mostrar `0` o el número exacto, y al hacer clic llevar al
listado de cuáles son.

S3. Dashboard "Logs": quitar el gráfico de Zabbix CPU. Debe ser un panel de
logs de distintas fuentes para análisis; hoy solo hay "syslog remoto y
contenedores". Agregar 2 fuentes más simulando otros equipos (si no existen,
simularlas). Siempre en el LAB.

S4. Mejorar las simulaciones del lab para que no queden "No Data" los grafos
de eventos (24 h, errores, avisos, informativos) y "Equipos sin respuesta:
detalle" en "Eventos"; igual en "Estado de la Red".

S5. Investigar formas más eficientes de mostrar el tráfico de red, tomando
como punto de partida los dashboards de Zabbix de Todd (Proveedores, Nodos,
VLAN por nodo, Enlaces; luego secundarios). Buscar un dashboard general
resumido con acceso a cada detalle y vuelta al principal.

S6. Armar un plan de acción para las mejoras detectadas y anotadas.

## Tasks

- [x] T1 (S1,S2) KPIs de conteo que devuelven 0; "Equipos sin respuesta" con
  número y link al detalle; renombrar a "Eventos".
- [x] T2 (S3) Logs: quitar CPU de Zabbix; paneles Firewall y Red (switch/AP/OLT).
- [x] T3 (S4) Lab: simulator en `frontend` (syslog), backfill en ventana de
  24 h, siembra de Loki; vacío explícito en tablas.
- [x] T4 (S5) Relevar los dashboards de Todd y escribir el diseño hub+detalle.
- [x] T5 (S6) Plan de acción de mejoras.

## Log

L1 (2026-12-03): "Consideraciones: 1. Estado de la Red: Equipos caidos:
Muestra sin datos. Deberia ser un numero por ejemplo '0' ... 2. Tecnico:
Eventos y Salud: Cambiar el nombre ... a 'Eventos'; Equipos sin respuesta ...
'0' ... y link ... 3. Dashboard Logs: ... eliminar [gráfico de zabbix cpu] ...
Agregar 2 mas diferentes simulando la fuente de otros equipos. ... 4. Mejorar
las simulaciones del lab para que no queden 'No Data' ... 5. Investigar otras
maneras mas eficientes de mostrar el trafico de la red, usar como punto de
partida los dashboards de zabbix del cliente Todd ... 6. Si dejaste anotado
mejoras que hallaste, arma plan de accion para aplicarlas".

L2 (2026-12-03): T1-T5 hechas.

- Causa de "Sin datos": las consultas KPI devolvían 0 filas cuando no había
  problemas/equipos caídos. Ahora `problemas_graves`, `avisos`,
  `equipos_caidos_kpi` y `hosts_sin_respuesta_kpi` devuelven una fila con
  `{"n": $count(result)}`; el panel usa `lastNotNull` sobre `n`.
- Logs: el panel de CPU de Zabbix se eliminó; quedan `Syslog remoto y
  contenedores`, `Firewall` (host `fw|firewall|fortigate|pfsense`) y
  `Red: switch, APs y OLT` (`sw|switch|ap|olt|router`), regex case-insensitive.
- Lab: `lab-simulator` estaba creado solo en `backend` y no resolvía
  `rsyslog`; se recreó con `frontend`. Se sembraron 24 h de syslog en Loki
  (9.980 líneas en la ventana de 24 h). El backfill del simulator ahora usa
  ventanas de 24 h terminando en `now` (antes ponía el día calendario anterior
  y la mitad quedaba fuera de la vista de 24 h).
- Loki rechaza backfill sobre streams con datos vivos ("entry too far
  behind"); la siembra se hace sobre Loki vacío o por push directo a un stream
  aparte. Documentado en `docs/observabilidad-demo.md`.
- `Equipos sin respuesta`: el lab no tiene hosts caídos; el KPI muestra 0 y el
  detalle "Sin equipos caídos". Se probó sembrar una interfaz `available=2`
  por DB, pero el server la resetea porque el host es trapper-only; se descartó
  (no queda cambio en la DB).
- Todd: 404 dashboards, pero los de tráfico son **páginas** del dashboard
  "Global view" (12 páginas). Diseño y plan en
  `odd/tasks/trafico-red-hub.md`.

L3 (2026-12-03): P1, P2 y P3 del plan de tráfico.

- P1: `check_all.sh` valida cada dashboard con `/api/dashboards/uid/<uid>` y
  compara el título (detecta provisión atrasada). Probado con un dashboard
  temporal: reporta 404 y "HAY FALLAS".
- P2: compara `dev:inodo` del directorio host contra el del contenedor; falla
  con la orden de recrear si difieren.
- P3: `gen_trafico.py` ahora genera el hub `red-capacidad` (tarjetas por
  dominio con link) y los detalles `trafico-proveedores|nucleo|acceso|
  servicios|pon|wifi`, ocultos del menú, con panel "← Volver". `nav_links.py`
  oculta los uids con prefijo `trafico-`. Verificado con `/api/ds/query`: las
  tarjetas devuelven 56.9 / 38.6 / 50 % y check_all valida 17 dashboards.

L4 (2026-12-03): hub con nombres y visualizaciones variadas.

- Series del hub con **host + interfaz** (`Firewall WAN-A`, `Servidor 1 eth0`,
  `OLT 0/1/1`) vía `displayName` por `byFrameRefID`; se acabó el
  "Utilizacion LAN (%)" sin dueño.
- "Acceso" → **"Switch Acceso"**, con solo los puertos del switch.
- Colores estables por tipo de equipo (paleta Okabe-Ito) en barras y líneas;
  umbrales en baldosas y agujas.
- Mix de paneles por dominio: bargauge, stat grid, timeseries, gauge radial y
  stat con sparkline. Investigación y alternativas en
  `docs/visualizacion-grafana.md`.

L5 (2026-12-03): nombres reales, unidades claras y colores por tipo.

- El override `displayName` por `byFrameRefID` aplicaba el nombre del primer
  target a todas las series (el plugin devuelve un frame por target con el
  campo `Value`). Se pasó a la función **`setAlias`** del plugin, que setea
  `frame.name`/`displayNameFromDS` por serie. Colores por tipo vía `byName`.
- Unidades por dominio: Proveedores %, Nodos y Switch **Mbps de entrada**,
  Servidores **Mbps**, PON % (con descripción: es uso del enlace, no usuarios),
  WiFi **clientes** enteros. Títulos con la unidad.
- "Switch Acceso (Mbps)" con nombres a la izquierda para que se lea la
  interfaz sin entrar al detalle.
- Detalles: WiFi (radio) y PON (ONUs/utilización) también con alias.

L6 (2026-12-03): nombres del switch y Capacidades.

- Switch Acceso: el alias es solo la interfaz (`Gi1/0/1`); el título de la
  tarjeta ya dice el equipo, y así no se corta la columna de nombres.
- Capacidades: 3 filas (CPU, Memoria, Disco) con **gauge** del estado actual
  (umbrales 70/85 %) y **time series** de 6 h por equipo. `setAlias($__zbx_host)`
  para nombres cortos; el plugin resuelve el host por serie en consultas de grupo.

L7 (2026-12-03): P4, P5 y P6 del plan de tráfico.

- P4 VLAN por nodo: en el lab las VLANs son interfaces lógicas (`section:
  vlan`) del switch de acceso y del core; la LLD crea los ítems y el hub suma
  la tarjeta "VLAN por nodo (Mbps)" con detalle `trafico-vlan` (un panel por
  nodo, una línea por VLAN). En sitio real las descubre el mapper.
- P5 siembra reproducible: `scripts/lab_sembrar_logs.py` (push directo a Loki
  con `filename` por corrida). Documentado junto con las consultas de Explore.
- P6 Logs: variable `Equipo` (label_values de Loki) y panel "Logs del equipo
  seleccionado"; consultas sugeridas para Explore.
