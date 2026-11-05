# ejemplo 401/402 — recrear hosts y gráficos

Objetivo: recrear los hosts SW-ejemplo-401/402 (eliminados) y activar sus gráficos
en NODOS y VLAN POR NODO como los demás ejemplo. Branch: `Sitio-A-hw-mapper`.
Entorno: Zabbix 7.4 (Sitio-A). Herramientas: API token (transient) + mapper + DB.

## Specs

- **S1** Crear hosts `SW-ejemplo-401` (10.0.0.6) y `SW-ejemplo-402` (10.0.0.8),
  grupo `Switches` (24), template `Mikrotik CHR` (10885), interfaz SNMP v2
  `public` puerto 161, igual que los 8 hosts existentes.
- **S2** Macro por host `{$Sitio-A.VLAN.MATCHES}`:
  401 = `^(vlan105|vlan160|vlan220|vlan225|vlan230|vlan235|vlan250|vlan301|vlan305|vlan320)$`
  (las 10 VLANs operativamente up). 402 = `^$` (vlan10 y vlan499 están down).
- **S3** Agregar ambos hosts a `/opt/monitoring/vlan_mapper_config.json`
  (`hw: true`) y correr el mapper: publica `net.vlan.map`, `net.if.map` y las
  métricas hw. Backup del config antes de editar.
- **S4** Gráficos de 401 como los demás nodos:
  - `MKT 401 - VLANs` manual (patrón graph 13176, 200x900) sobre los ítems
    `vlan*` descubiertos por la LLD (in/out por VLAN).
  - `NODO 4 - MKT 401 CPU avg` manual (patrón graph 8406) sobre
    `system.hw.cpu.avg`.
  - Tráfico: **lo crea la LLD** (graph descubierto `Interface PUBLICA():
    Network traffic`, flags=4). No se crea a mano.
- **S5** Dashboard NODOS: 4 widgets nuevos para 401 (tráfico x0 w46 h6,
  CPU avg x46 w13 h6, disco x59 w13 h3, RAM x59 w13 h3 y+3) en la fila libre
  y=53. Sumar 401 a los dos topitems (67523, 67524).
- **S6** Dashboard VLAN POR NODO: comprimir los 8 gráficos existentes
  (601/602/701 a 6, 702 a 8, 703/704 y 501 a 7, 502 a 6; total 53) y agregar
  `MKT 401 - VLANs` (9 filas) al final. Un único `dashboard.update` con el
  payload completo (12 páginas).
- **S7** ejemplo-402: host creado y monitoreado, **sin gráficos ni widgets** por
  ahora (decisión del usuario: no tiene VLANs up ni tráfico).
- **S8** Verificación: tráfico real de 401 (~13 Gbps por PUBLICA/USUARIOS),
  query de salud del dashboard en 0 filas, páginas hermanas intactas, 0
  solapamientos.

## Tasks

- [x] T1 host.create 401/402 + macro (S1, S2) — hostids **10886** (401) / **10887** (402),
  grupo 24, template 10885, SNMP v2 public, macros aplicadas.
- [x] T2 mapper config + corrida (S3) — hosts agregados (10 en total), corrida con
  `--config` (sin `--config` usa el DEFAULT embebido y no procesa nada):
  `net.vlan.map`, `net.if.map` y hw publicados para ambos.
- [x] T3 verificar LLD (S3, S4) — 401: 10 ítems `net.vlan.in/out` (vlan10 filtrada por
  la macro), 3 ítems de interfaz (PUBLICA 73, USUARIOS 74, NAS 72), graph descubierto
  **13206** `Interface PUBLICA()` flags=4; hw con datos (CPU 35 %, disco 54,2 %, RAM 45 %).
- [x] T4 graph.create (S4) — **13211** `MKT 401 - VLANs` (20 ítems) y **13212**
  `NODO 4 - MKT 401 CPU avg` (sobre `system.hw.cpu.avg` 158379).
- [x] T5 dashboard.update (S5, S6) — NODOS 34→38 widgets (68398-68401 en y=53),
  topitems 67523/67524 con 9 hostids; VLAN POR NODO 8→9 widgets con alturas
  comprimidas: 601/602 6, 701 6, 702 9, 703 7, 704 7, 501 7, 502 6 y 401 10
  (y=54..64). Un solo PUT.
- [x] T6 verificación y docs (S8) — salud 0 filas, hermanas intactas, 0 solapamientos;
  docs actualizados (`vlan-lld-Sitio-A.md` tabla CHR, `graficos-Sitio-A.md` inventario).

## Log

- L1 (2026-11-05): "Se volvieron a habilitar los ejemplo 401/402 por un falla en
  los demas nodos, es preciso volver a crear los hosts y activar los graficos
  como los demas ejemplo. Te paso como referencia el listado que me paso el
  cliente que hay que respetar a raja tabla porque es la ley aunque las
  interfaces (como en SW-ejemplo-Ext) muestren otra cosa en desccripcion. Verifica
  que las interfaces tengan trafico, guiate de los demas hosts y crea los
  graficos para el dashboard en NODOS y VLAN POR NODO. Si hay dudas cortas y
  consultas, no avances por que si.
  ejemplo 401 => SW-ejemplo-Ext interface: Nodo 402 - sfp-sfpplus7
  ejemplo 401=> SW-HUAWEI-INT Interface XGigabitEthernet0/0/9(ejemplo-401)
  ejemplo 402 => SW-ejemplo-Ext interface: sfp-sfpplus8
  ejemplo 402=> SW-HUAWEI-INT Interface XGigabitEthernet0/0/15(ejemplo-402)"
- L2 (2026-11-05): no existen hosts 401/402; eran 10842/10843, eliminados. IPs
  descubiertas por ARP/FDB de SW-ejemplo-Ext y confirmadas por SNMP: .56 = ejemplo-401,
  .58 = ejemplo-402 (RouterOS CHR, 20 cores).
- L3 (2026-11-05): tráfico medido (2 muestras, 5 s): 401 PUBLICA 13.1 Gbps in /
  1.1 Gbps out, USUARIOS 1.5 in / 13.0 out (nodo absorbiendo carga); 402 0 Mbps
  en las tres interfaces. VLANs up en 401: 105/160/220/225/230/235/250/301/305/320;
  en 402 solo vlan10 y vlan499, ambas down.
- L4 (2026-11-05): decisión del usuario: 402 sin gráficos por ahora; comprimir
  los 8 gráficos de VLAN POR NODO y meter 401 en la misma página. Confirmado
  que el grid es fijo 72x64 (`defines.inc.php`), no se puede ampliar.
- L5 (2026-11-05 17:05): ejecutado. Backup en
  `/home/zabbix/backups/ejemplo401-402-20261105-165821/` (dashboard-1.json,
  tables.sql, config del mapper). Verificación: salud del dashboard 0 filas;
  NODOS 38 widgets (401 en y=53, alto máx 59); VLAN POR NODO 9 widgets (alto 64);
  hermanas byte-idénticas en ids de widget. Datos: PUBLICA 401 con muestras
  (hasta 42 Gbps de pico medido por contador), VLANs 401 con 4 muestras c/u,
  hw con datos en ambos hosts. 402 queda con host y monitoreo (CPU 0 %, RAM
  18,8 %, disco 54,2 %) pero sin gráficos, según S7.
- L6 (2026-11-05): el mapper **exige** `--config /opt/monitoring/vlan_mapper_config.json`;
  sin el flag usa `DEFAULT_CONFIG` embebido y no procesa los hosts del archivo.
  El cron ya lo pasa en ambas líneas (30 min y hw-only de 1 min). El log del
  cron de 1 min (`vlan_mapper_hw.log`) ya toma 401/402.
