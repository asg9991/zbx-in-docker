# Simplificar dashboards y mapas del lab

Objetivo: menos dashboards, más claros para el humano. Un dashboard de cliente
(estado de la red + servicios) y uno técnico (eventos + salud del monitoreo).
Tres mapas con nombres de uso diario.

Branch: `develop`. Delivery: `single-pr` (no se publica sin pedido).
Runner: `bash scripts/check_all.sh`.

## Specs

S1. Unificar el dashboard de cliente "Estado de la Red" con "Estado de servicio":
un solo dashboard con semáforos de servicio y salud de la red, con vista
intuitiva para ver qué pasa en la red.

S2. Unificar "Eventos de la red" con "Salud del monitoreo" en un dashboard
técnico, también con vista intuitiva.

S3. Renombrar el dashboard "Tecnico - observabilidad y logs" a "Logs".

S4. Renombrar el mapa "Mapa de red" a "General".

S5. Eliminar el mapa "Mapa - núcleo y servidores" y crear dos:
- "Access Point": switch y APs.
- "Servidores": el core y los servidores.

S6. Los generadores y gates siguen sincronizados (`gen_queries`, `nav_links`,
`gen_trafico`, higiene de dashboards) y la documentación refleja los nombres.

Supuestos (se reportan al cierre):
- A1. El dashboard unificado de cliente conserva el título "Estado de la Red" y
  el uid `estado-servicio` (links existentes siguen funcionando). Lo genera
  `gen_servicios.py`, que pasa a emitir `Cliente/estado-servicio.json`; se
  elimina `Cliente/servicios.json`.
- A2. El dashboard unificado técnico se llama "Eventos y salud" y conserva el
  uid `salud-monitoreo`; se elimina `Tecnico/eventos.json`.
- A3. "General" conserva el uid `mapa-lab` (solo cambia el título).
- A4. Los tres mapas viven en la carpeta Tecnico (audiencia `mapa`).

## Tasks

- [x] T1 (S1) Generador del dashboard de cliente unificado + fragmento de paneles de red; eliminar `servicios.json`.
- [x] T2 (S2) Fusionar eventos + salud en `salud-monitoreo.json`; eliminar `eventos.json`.
- [x] T3 (S3) Renombrar "Tecnico - observabilidad y logs" a "Logs".
- [x] T4 (S4,S5) Mapas: renombrar General, eliminar mapa-lab-core, crear Access Point y Servidores, regenerar.
- [x] T5 (S6) Docs (MANIFEST, README, demo, revisión-coherencia §5.1, mapas-red) y gates verdes.

## Log

L1 (2026-12-02): "Bueno seguimos con el lab de zbx-in-docker ahora: Quiero
simplificar aun mas los dashboards tanto para cliente como tecnico.
1. Unificar dashboard: a) Estado de la Red con Estado de servicio. b) Eventos
de la red y Salud del monitoreo. Tanto en a) como en b) crear una vista
intuitiva a la vista del humano para ver que pasa en la red.
2. Cambiar nombre de dash "Tecnico - observabilidad y logs" a "Logs"
3. Cambiar nombre de Mapas: a) "Mapa de red" por "General". b) Eliminar
"Mapa - núcleo y servidores" y crear nuevo mapa con switch y APs con nombre
"Access Point" y otro mapa para sevidores que sea el core y los servers bajo el
nombre de "Servidores""

L2 (2026-12-02): T1-T5 hechas. Commits en develop: b708597 (cliente),
fe27a48 (técnico), fb81533 (mapas), 9b46479 (docs).

Evidencia:
- `gen_servicios.py --resolve` → Cliente/estado-servicio.json, 11 paneles
  (5 servicios + 6 de salud); se eliminó servicios.json.
- Tecnico/salud-monitoreo.json: 10 paneles (3 stats + eventos 24 h + 3 logs
  + 3 detalles); se eliminó eventos.json. Uid salud-monitoreo, título
  "Eventos y salud".
- Tecnico/observabilidad-tecnica.json: título "Logs" (uid intacto).
- Mapas: mapa-lab → "General" (13 nodos), mapa-access-point (3),
  mapa-servidores (3); eliminado lab-core/mapa-lab-core.
- `gen_queries --check`, `nav_links --check`, `gen_trafico --check`: ok.
- `bash scripts/check_all.sh`: TODO OK (6 + 50 tests, higiene, 10 dashboards).

Incidente encontrado: el contenedor Grafana tenía un bind mount viejo
(inodo distinto al directorio actual) desde ~17:29; la provisión fallaba con
"readdirent /var/lib/grafana/dashboards: no such file or directory" y la API
seguía sirviendo los dashboards viejos desde la DB. Se corrigió recreando el
contenedor (`up -d --force-recreate grafana`); la provisión levantó las 10
dashboards y borró servicios/eventos/mapa-lab-core (404).
