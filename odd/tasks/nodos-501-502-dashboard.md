# Nodos 501/502: gráficas de tráfico, CPU/RAM/disco y VLANs

Objetivo: devolver al dashboard 1 de Sitio-A los nodos 501 y 502 tras la migración de
VLANs desde 701/702/704. Branch: Sitio-A-hw-mapper. Método: docs/graficos-Sitio-A.md +
docs/dashboard-update.md (ritual completo). Token de API: nunca en archivos.

## Specs

- S1. `{$Sitio-A.VLAN.MATCHES}` de SW-ejemplo-501 = `^(vlan120|vlan140|vlan145|vlan175|vlan180|vlan190|vlan240|vlan245)$`.
- S2. `{$Sitio-A.VLAN.MATCHES}` de SW-ejemplo-502 = `^(vlan110|vlan155|vlan195|vlan215|vlan310|vlan315)$` (vlan235 queda FUERA, decisión del usuario).
- S3. Crear graphs manuales `MKT 501 - VLANs` (16 series) y `MKT 502 - VLANs` (12 series), patrón 3.2: enviados coloreados drawtype 2 primero, recibidos grises drawtype 0 después, 900x200, show_legend=1.
- S4. NODOS (página 17866): 4 widgets por nodo (uplink 46x6, CPU 13x6, DISK 13x3, RAM 13x3) con 501 en y=40 y 502 en y=46. Uplinks: graph 13157 (501) y 13155 (502). CPU: graph 8406 y 8407. Gauges: 134729/134730 y 134732/134733.
- S5. VLAN POR NODO (página 17867): widgets `MKT 501 - VLANs` (0,49 72x10) y `MKT 502 - VLANs` (0,59 72x9).
- S6. No tocar los widgets VLAN de 701/702/704 (decisión del usuario: quedan como están).
- S7. Ritual de dashboard: backup JSON + export + pg_dump, clon, validación con dashboard temporal, un solo dashboard.update, verificación por página (hermanas intactas).
- S8. Verificación: 0 widgets rotos en dashboard 1, series con ítems status=0 y tráfico real en las VLANs.

## Tasks

- [x] T1 (S1,S2): macros por `usermacro.update` (hostmacroid 8242 / 8233) + LLD forzada (mapa invertido y real). Ítems: 501 = 8 activos, 502 = 6 activos + vlan235 deshabilitada. [inline]
- [x] T2 (S3): graphs `MKT 501 - VLANs` = 13176 (16 series), `MKT 502 - VLANs` = 13177 (12 series). [inline]
- [x] T3 (S4,S5,S7): NODOS 26→34 (widgets 68254-68261), VLAN POR NODO 6→8 (68262, 68263). 12 páginas, hermanas intactas por ID. [inline]
- [x] T4 (S6,S8): 0 rotos nuevos; los 3 rotos que reporta la query son preexistentes (ver L5). [inline]

Pendiente fuera de alcance (decisión del usuario): bug del cron `--hw-only`
(`TypeError` en `filter_if_map`, hw sólo cada 30 min). No se toca en esta pasada.

## Log

- L1 (2026-11-02, pedido del usuario, textual): "Es neceario agregar las graficas nuevamente de los mikrotik 501 y 502. Luego de un problema en los nodos 701/702/704 fue preciso migrar nuevamente a los 501/502 las vlans de servicio. Verifica antes de modificar algo. Hay que agregar los graficos de trafico, cpu/ram/mem en la pestaña NODOS del dashboard y tambien el trafico de vlans en la pestaña VLAN POR NODO. Verifica en la documentacion que estaria allanado el camino para la modificacion del dashboard. Si hay dudas frena y consultas."
- L2: decisiones del usuario (2026-11-02): a) vlan235 fuera de 502; b) widgets VLAN de 701/702/704 quedan como están; c) el bug del `--hw-only` se deja para después de esta pasada.
- L3: verificación previa: 501/502 arriba (available=1), template 10885. Tráfico SNMP medido: 501 = 120/140/145/175/180/190/240/245; 502 = 110/155/195/215/310/315 (+235 en 0). 701/702/704 en 0 Mbps en todas sus VLANs; 703 con tráfico.
- L4 (2026-11-02): ejecución. Backup en `/home/zabbix/backups/dashboard-501-502-<ts>/`
  (dashboard-1.json, pre-update.json, tables.sql). Macros: 501 con las 8 VLANs,
  502 con las 6 (vlan235 fuera, ítem deshabilitado por la LLD). Tráfico verificado
  de 2,9 a 48 Mbps por VLAN. Dashboard: un solo `dashboard.update` tras validar con
  un dashboard temporal (428, borrado). Minas nuevas: grid 72x64 (hubo que usar
  h8/h7 en VLAN POR NODO), `configuration.export` no acepta dashboards en 7.4,
  los gauges no llevan `reference`.
- L5 (2026-11-02): hallazgos FUERA de alcance, no tocados: 3 widgets quedaron rotos
  por la migración (ítems deshabilitados el 1-2/11): 67522 (702 PUBLICA, graph
  13057), 67621 (patrullarural, graph 13089, 602) y 67628 (southernseeds, graph
  13096, 704). El 702 no tiene ningún graph PUBLICA con ítems vivos; southernseeds
  ahora vive en 501 (ítems 158316/158318 habilitados); patrullarural no tiene ítem
  vivo (el viejo `Enlace-patrullarural` y el `<pppoe-suscriptor-3334>` están
  deshabilitados). Requiere una pasada aparte para re-apuntar.
- L6 (2026-11-02): pendiente diferido por el usuario: bug del cron `--hw-only`
  (crash en `filter_if_map`; hw sólo se actualiza cada 30 min y el log suma ~10 MB).
- L7 (2026-11-02): resueltos los 3 widgets rotos de L5 (backups
  `/home/zabbix/backups/dashboard-widgets-20261102-103822/` y
  `/home/zabbix/backups/dashboard-orphans-20261102-110148/`):
  - 67522 (702 PUBLICA): el ifIndex cambió 91 -> 112. La LLD creó los items
    (158310/158311) pero **no** el graph: el nombre `Interface PUBLICA(): Network traffic`
    colisionaba con el graph huérfano del ifIndex viejo (13057). Se borraron los
    huérfanos (13057/13058 + 7 más) y se forzó `net.if.map`; la LLD creó **13180**
    (PUBLICA) y **13179** (USUARIOS) con `flags=4`. El widget se re-apuntó a 13180
    por SQL (el `widget_field` había caído por FK) y se recargó la caché.
  - 67628 (southernseeds): la sesión vive en 501; re-apuntado a **13163**.
  - 67621 (patrullarural): no existe en ningún nodo (mapa PPP vacío en los 8);
    widget **eliminado** de USUARIOS DEDICADOS (8 -> 7).
  Verificación: query de salud del dashboard en **0 filas**; conteos del resto
  de páginas intactos; 13180 con 2 items vivos y `flags=4`.
- L8 (2026-11-02): regla del usuario: **nada de interfaces ni graphs creados a
  mano**; la LLD es dueña del descubrimiento. Si la LLD no crea el graph de una
  interfaz, la causa esperable es la colisión de nombre con el graph huérfano
  del ifIndex viejo: se borra el huérfano y se fuerza el mapa, nunca se crea un
  graph manual (el manual además vuelve a bloquear a la LLD).
