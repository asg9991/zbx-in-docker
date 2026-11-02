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

- T1 (S1,S2): macros por `usermacro.update` (solo la macro objetivo) + forzar LLD. [inline]
- T2 (S3): crear los 2 graphs manuales. [inline]
- T3 (S4,S5,S7): alta de widgets en NODOS y VLAN POR NODO. [inline]
- T4 (S6,S8): verificación final. [inline]

Pendiente fuera de alcance (decisión del usuario): bug del cron `--hw-only`
(`TypeError` en `filter_if_map`, hw sólo cada 30 min). No se toca en esta pasada.

## Log

- L1 (2026-11-02, pedido del usuario, textual): "Es neceario agregar las graficas nuevamente de los mikrotik 501 y 502. Luego de un problema en los nodos 701/702/704 fue preciso migrar nuevamente a los 501/502 las vlans de servicio. Verifica antes de modificar algo. Hay que agregar los graficos de trafico, cpu/ram/mem en la pestaña NODOS del dashboard y tambien el trafico de vlans en la pestaña VLAN POR NODO. Verifica en la documentacion que estaria allanado el camino para la modificacion del dashboard. Si hay dudas frena y consultas."
- L2: decisiones del usuario (2026-11-02): a) vlan235 fuera de 502; b) widgets VLAN de 701/702/704 quedan como están; c) el bug del `--hw-only` se deja para después de esta pasada.
- L3: verificación previa: 501/502 arriba (available=1), template 10885. Tráfico SNMP medido: 501 = 120/140/145/175/180/190/240/245; 502 = 110/155/195/215/310/315 (+235 en 0). 701/702/704 en 0 Mbps en todas sus VLANs; 703 con tráfico.
