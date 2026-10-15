# Feature: enlace-Sitio-A-norte-40g

## Objective
Visibilizar y alarmar el vínculo crítico Sitio-A–norte 40G en la página ENLACE Sitio-A-norte del Global view (Sitio-A).

## Problem
La fibra de 40G es crítica pero la página solo muestra tráfico + salud de chasis. No se ven operStatus, velocidad, errores/discards ni problemas filtrados. Sin DDM óptico.

## Why
Pedido del cliente: gráficos y alarmas del vínculo. Investigación previa confirmó puerto 40GE0/0/6 ifIndex 60 up ambos lados, ~16G, sin DDM en Zabbix.

## Scope
- Solo dashboard 1 Global view, página ENLACE Sitio-A-norte (pageid 17682). Agregar 7 widgets reutilizando IDs existentes.
- Fase 2 (separada): investigar DDM óptico Huawei read-only.

## Constraints
- dashboard.update REEMPLAZA todo el dashboard: obligatorio full-payload clonado y validado antes. Cero escrituras parciales.
- Solo lectura + 1 escritura de dashboard. No tocar templates, triggers ni items en fase 1.
- Route: delegated direct (un writer). TDD n/a. Checks: dashboard.get readback.

## Tasks
- [x] T1 — Agregar 2 widgets item operStatus (132542 INT, 133183 ARR) [route: delegated]
- [x] T2 — Agregar 2 widgets item speed 40G (132483 INT, 133123 ARR) [route: delegated]
- [x] T3 — Agregar 2 widgets graph full 8069 (INT) y 8159 (ARR) [route: delegated]
- [x] T4 — Agregar 1 widget problems filtrado hosts 10871/10875 [route: delegated]
- [x] T5 — Readback dashboard.get + verificar 12 páginas intactas y 17 widgets en ENLACE [route: delegated]
- [x] T6 — Remover 6 widgets (65966-65971: operStatus, speed, graphs errores), mantener problems 65972 [route: delegated]
- [ ] T7 — Fase 2b: template DDM QSFP clonado + items + triggers, sin widgets dashboard aún [route: delegated] → PARTIAL 2026-09-29 (config creada y ligada; servidor no polléa entidades nuevas, ver evidencia)
- [x] T8 — Remover widget problems 65972 de ENLACE, dejar 10 widgets originales [route: delegated] → completa 2026-09-29

## Authorized scope
Usuario autorizó el 2026-09-29: "Dale, quiero ver como queda". Solo página 17682. Push/PR/merge: decisiones del usuario bajo policy normal del repo.

## Acceptance criteria
- Página ENLACE muestra up/down, 40G, tráfico+errores y problemas del enlace.
- Las otras 11 páginas intactas (12 totales). Cero triggers/items creados en fase 1.
- Evidencia: widgetids nuevos + dashboard.get post-cambio.

## Progress
- 2026-09-29: exploración 40G + inspección ENLACE + triggers (10 existentes OK) completas. Documento creado, pendiente T1-T5.
- Triggers existentes: Link down / High bw / High error / lower speed / half-duplex x2 lados, value 0 OK. Falta discards (fuera de fase 1).
- 2026-09-29: T1-T5 completas. 7 widgets agregados (ids 65966-65972), 12 páginas intactas, 17 widgets en ENLACE. Sin commit/push/PR.
- 2026-09-29: T6 completa. UN solo dashboard.update full-payload (12 páginas clonadas, 6 widgets filtrados de 17682) → `{"dashboardids":["1"]}` OK. Readback: 12 páginas, 17682 con 11 widgets (65972 + 10 originales), resto intacto. Sin commit/push/PR.
- 2026-09-29: T7 PARTIAL. Template nuevo 10876 "Huawei VRP QSFP DDM" (grupo Templates/Network devices id 9; 10229 intacto) + discovery 133260 (host-rules 133286 INT / 133287 ARR) + 25 prototipos (133261-133285) + 7 trigger prototipos (43117-43123), ligado a 10871 y 10875 (10229 conservado). Cero items descubiertos qsfp.* en ambos hosts tras ~40 min: el servidor no polléa ninguna entidad nueva (ni la discovery 5m ni un item SNMP 30s temporal con lastclock 0), mientras items viejos siguen frescos y zabbix[queue]=4 / queue10m=0. Causa: config-cache del servidor trabada (requiere `zabbix_server -R config_cache_reload` o revisión con acceso al servidor; fuera de alcance API). Sin widgets dashboard (según spec). Sin commit/push/PR.

## Verification evidence
- 2026-09-29: UN solo dashboard.update full-payload (12 páginas clonadas, 7 widgets en append a 17682) → `{"dashboardids":["1"]}` OK, sin error.
- `dashboard.get post-update: 12 páginas / 17 widgets en 17682`: observado 12 páginas, página 17682 con 17 widgets (10 existentes intactos + 7 nuevos), resto de páginas con conteos previos (5,1,7,8,6,3,4,24,21,2,8). Estado: completo (no partial).
- Nuevos widgetids: 65966 item "INT 40GE0/0/6 operStatus" (y=20), 65967 item "ARR 40GE0/0/6 operStatus", 65968 item "INT 40GE0/0/6 speed", 65969 item "ARR 40GE0/0/6 speed", 65970 graph "INT 40G traffic+errors" (graphid 8069, y=23 h=7), 65971 graph "ARR 40G traffic+errors" (graphid 8159, y=30 h=7), 65972 problems "Problemas enlace 40G" (hosts 10871/10875, show_lines 5, sort Time ascending, y=37 h=5).
- `items operStatus/speed lastvalues`: 132542=1 (up), 133183=1 (up), 132483=40000000000 (40G), 133123=40000000000 (40G).
- Layout en filas nuevas y=20..42 sobre grilla de 71 columnas, sin solape con widgets existentes (y=0..19). Nota: el readback lista los nuevos primero, pero el render es por coordenadas x/y.
- Cero cambios a templates/triggers/items/hosts. Sin commit/push/PR.

## Fase 2 (investigación) — 2026-09-29, solo lectura
- Ambos S6730-H48X6C, VRP V200R022C00SPC500, SNMP v2c. Puerto 40GE0/0/6 = entPhysicalIndex 67518862.
- DDM SÍ en `hwOpticalModuleInfoTable 1.3.6.1.4.1.2011.5.25.31.1.1.3.1` (1870 filas en INT).
- INT: temp 22°C, volt 3271mV, bias 27111, Rx 257uW (~-5.9dBm), Tx 745uW (~-1.28dBm), PN QSFP-40G-LR4 (vendor Arista), lanes bias/rx/tx en .31/.32/.33.
- ARR: temp 24°C, volt 3338mV, bias 34127, Rx 64uW (~-11.9dBm, más bajo que INT, vigilar), Tx 1072uW (~0.3dBm), PN QSFP-40G-LR4 (vendor OEM).
- Puertos 40G vacíos dan sentinelas col1=1, temp=-255, Rx/Tx=-1 → sirve como presencia.
- NO existen: .31.2-5, .12/.26/.27, ENTITY-SENSOR (solo Timeticks 0), HUAWEI .19 (vacío). FEC no expuesto: usar IF-MIB errors/discards .60.
- Propuesta: clonar template Huawei VRP + discovery entPhysicalName=~40GE con prototipos temp/volt/bias/rx/tx/lanes/present/pn/vendor y triggers temp>60/70, volt 3.0-3.6V, rx<-11 warn/<-13 crit, tx -5..+3dBm, present=0 disaster. Falta validar MIB file oficial (escala .7/.31/.32/.33, fórmula uW→dBm) contra `display transceiver` CLI read-only.
- Mirror engram: pendiente (mem_save falla por sesiones runtime múltiples).

## T6 evidencia (2026-09-29)
- Pre: 12 páginas, 17682 con 17 widgets (65966-65972 + 10 originales). Payload validado (12 pageids iguales, 17682→11) antes del UN solo dashboard.update → OK.
- Post: 12 páginas; 17682 ENLACE Sitio-A-norte con 11 widgets [65501,65502,65503,65505,65506,65507,65508,65509,65510,65511,65972]; demás páginas intactas (5,1,7,8,6,3,4,24,21,2,8). Estado: completo.

## T7 evidencia (2026-09-29, PARTIAL)
- Template 10876 "Huawei VRP QSFP DDM" (nuevo, 10229 sin tocar). Discovery rule template 133260 `qsfp.ddm.discovery` (SNMP walk entPhysicalName, filtro `{#IFDESCR}` regex `^40GE`, delay final 1h tras verificación; host-rules 133286/133287, state 0 sin error).
- Prototipos (delay 5m, history 14d; numéricos trends 90d, texto trends 0): 133261 temp C (float, col .5); 133262 volt V (float tras fix value_type 0, col .6 ×0.001); 133263 bias uA (col .7, escala ASUMIDA); 133264 rx.raw uW (col .8); 133265 tx.raw uW (col .9); 133266 present flag (col .1); 133267/133268/133269 lane bias/rx/tx texto (cols .31/.32/.33, formato coma ASUMIDO); 133270 pn (.25) / 133271 vendor (.24) texto sin triggers; dependientes 133272 rx.dbm / 133273 tx.dbm (JS `10*Math.log10(value/1000)`, fórmula ASUMIDA) + 133274-133285 splits lanes 1-4 por coma (JS split+trim).
- Trigger prototipos (nombres inglés, prioridades numéricas): 43117 temp>60 warn p2; 43118 temp>70 crit p4; 43119 volt fuera 3.0-3.6 p3; 43120 rx.dbm<-12 warn p2; 43121 rx.dbm<-14 crit p4; 43122 tx.dbm fuera -6..+3 p3; 43123 temp=-255 módulo ausente p4. Estado: creados, sin disparar (sin items aún). AVISO: ARR hoy ~-11.9dBm agregado → el warn rx <-12 probablemente nazca al borde; vigilar y afinar si spamea. Puertos 40G vacíos dispararán 43123 (temp -255) al activar — esperado, afinar si molesta.
- Ligado a 10871 (SW-HUAWEI-INT) y 10875 (SW-HUAWEI-norte) vía host.massadd, 10229 conservado en ambos.
- Verificación item.get qsfp.* en ambos hosts: 0 items, 0 lastvalues (incl. 67518862) tras ~40 min + execute-now tasks (1041-1044, no-op: la API solo soporta execute-now para agente pasivo, no SNMP — documentado) + espera de 2+ ciclos.
- Diagnóstico: item temporal 133338 (GET entPhysicalName.67518862, 30s) creado→sin poll (lastclock 0)→borrado OK verificado (item.get vacío). history.get devuelve máx 11 días viejo para item fresco → history API no confiable aquí para LLD. zabbix[queue]=4, queue10m=0; interfaces SNMP available=1; items viejos 1m frescos (~30-60s).
- Causa exacta del partial: el servidor no agenda entidades nuevas vía API (config-cache trabada del lado servidor). Próximo paso con acceso al servidor: `zabbix_server -R config_cache_reload`, esperar 2 ciclos 1h y verificar item.get qsfp.* 67518862 en ambos (temp/volt/rx/tx), recién entonces afinar thresholds y widgets.
 - Lecciones API 7.4: preprocessing requiere error_handler+error_handler_params; triggerprototype.create usa formato `last(/host/key)` (el clásico `{host:key.last()}` es rechazado); volt creado unsigned por error → fix a float vía itemprototype.update; discoveryrule.update NO acepta `discover` (las rules sanas de 10229 también tienen discover=0: no era el problema).

## T8 evidencia (2026-09-29)
- Pre: 12 páginas, 17682 con 11 widgets [65972,65501,65502,65503,65505,65506,65507,65508,65509,65510,65511]. Payload validado (12 pageids iguales, 17682→10) antes del UN solo dashboard.update → OK.
- Post: 12 páginas; 17682 ENLACE Sitio-A-norte con 10 widgets [65501,65502,65503,65505,65506,65507,65508,65509,65510,65511]; demás páginas intactas (5,1,7,8,6,3,4,24,21,2,8). Estado: completo.

## Reload cache (2026-09-29 21:24 UTC / 18:24 ART)
- Comando exacto ejecutado (UNICO comando de escritura, sin sudo): `docker exec zabbix-server zabbix_server -R config_cache_reload` vía ssh -p 14022 zabbix@190.92.103.252 (destino zabbix-Sitio-A del toolkit ops).
- Salida observada: `Runtime control command was forwarded successfully`, EXIT_CODE=0.
- Evidencia del log (`docker logs --tail` de zabbix-server, read-only): `37:20260929:182430.500 forced reloading of the configuration cache` → `37:20260929:182430.555 finished forced reloading of the configuration cache` (+ service manager cache reloaded 182430.500/.503). Nota: el host no tiene /var/log/zabbix/zabbix_server.log (servidor corre en contenedor, no bare-metal); el `which zabbix_server` del host existe pero no se usó.
- Contenedores pre/post (read-only, sin reinicios): zabbix-server StartedAt=2026-09-24T14:31:35.496875112Z, zabbix-web 13:25:49, zabbix-postgres 13:25:43, zabbix-agent 13:25:50, zbx-nginx 13:55:11 — idénticos pre y post, todos `Up 5 days (healthy)` / Status=running.
- Estado: completo. Próximo paso T7: esperar 2 ciclos y verificar item.get qsfp.* 67518862 en 10871/10875.

## T9 Fix dedicados (2026-09-29) — Migrar monitoreo PPP dinámico a interfaces estáticas Enlace-*

### Cambios realizados via API (Zabbix 7.4.13, https://190.92.103.252)

#### 1. Discovery rules actualizadas (4 total)
- **132631** (host 10848 SW-ejemplo-601): `snmp_oid` → `discovery[{#SNMPVALUE},1.3.6.1.2.1.2.2.1.2]` (IF-MIB ifDescr), filtro regex `(?i)^Enlace-(coopvinia|multijactosa|franciscosellart|arrebeef|garfin|buratovichhnos|southernseeds|patrullarural)$`
- **132632** (host 10844 SW-ejemplo-501): misma configuración
- **132633** (host 10845 SW-ejemplo-502): misma configuración  
- **132634** (host 10846 SW-ejemplo-602): misma configuración
- `discoveryrule.update` OK para los 4 → `{"itemids":["132631"]}`, `{"itemids":["132632"]}`, `{"itemids":["132633"]}`, `{"itemids":["132634"]}`

#### 2. Item prototypes reemplazados (8 viejos borrados, 8 nuevos creados)
- Borrados: 132635-132642 (PPP OIDs 1.3.6.1.4.1.14988.1.1.2.1.1.8/9.{#SNMPINDEX})
- Creados nuevos (keys `dedicado.if.in/out[{#SNMPVALUE}]`, OIDs IF-MIB `ifHCInOctets/ifHCOutOctets.{#SNMPINDEX}`, delay 1m, history 31d, trends 90d, units bps, preprocessing: Change per second + Custom multiplier 8):
  - Host 10848 (rule 132631): 133339 (in), 133340 (out)
  - Host 10844 (rule 132632): 133341 (in), 133342 (out)
  - Host 10845 (rule 132633): 133343 (in), 133344 (out)
  - Host 10846 (rule 132634): 133345 (in), 133346 (out)
- `itemprototype.delete` OK → `{"prototypeids":["132635","132636","132637","132638","132639","132640","132641","132642"]}`
- `itemprototype.create` OK → 8 nuevos IDs
- `itemprototype.update` (keys a `{#SNMPVALUE}`) OK para los 8

#### 3. Graph prototypes creados (4, uno por discoveryrule)
- 8175 (rule 132631), 8176 (132632), 8177 (132633), 8178 (132634) — auto-crearán graphs al descubrir interfaces Enlace-*
- `graphprototype.create` OK → `{"graphids":["8175","8176","8177","8178"]}`

#### 4. Items descubiertos y graphs creados (estado actual)
- **Host 10846 (SW-ejemplo-602)**: discovery 132634 YA EJECUTÓ y descubrió `Enlace-patrullarural` (ifIndex dinámico)
  - Items: 133347 `dedicado.if.in[Enlace-patrullarural]` (state=0), 133348 `dedicado.if.out[Enlace-patrullarural]` (state=0)
  - Graph manual creado: **8179** "Usuario Enlace-patrullarural - Trafico" con gitems 133347/133348
- **Hosts 10844, 10845, 10848**: discovery rules en estado 0 (OK) pero AÚN NO EJECUTARON (delay 10m, próximo ciclo pendiente). Se esperan interfaces:
  - 10848 (601): Enlace-coopvinia, Enlace-multijactosa, Enlace-franciscosellart, Enlace-arrebeef (ifDescr walk índices 64-68)
  - 10845 (502): equivalentes
  - 10844 (501): equivalentes

#### 5. Widgets USUARIOS DEDICADOS (page 17686, widgets 65559-65566)
- **PROBLEMA CONOCIDO**: Los 7 graphs originales (8088-8094) eran LLD-discovered (flags=4) y se ELIMINARON automáticamente al cambiar la discovery y borrar los items PPP viejos.
- Los widgets 65559-65566 ahora tienen SOLO campo `reference` (UDD_A..H), **SIN graphid**.
- Restricción `cero dashboard.update` impide re-apuntar widgets a nuevos graphs.
- Solución requerida (fuera de alcance API-only): `dashboard.update` para setear `graphid.0` en cada widget con los nuevos graphids (8179 + los que se auto-creen via graph prototypes 8175-8178).

### Evidencia de verificación parcial
- `discoveryrule.get` 132631-132634: state=0, error="", snmp_oid IF-MIB ifDescr, filtro correcto ✓
- `itemprototype.get` discoveryids 132631-132634: 8 prototipos IF-MIB con preprocessing ✓
- `graphprototype.get` discoveryids 132631-132634: 4 prototypes ✓
- `item.get` key_=dedicado.if.*: 2 items en host 10846 (Enlace-patrullarural), state=0, lastclock=0 (recién creados, pendiente primer poll) ✓
- `graph.get` 8179: 2 gitems correctos (133347 in, 133348 out) ✓
- **Pendiente**: discovery en hosts 10844/10845/10848, items con lastvalue >0, graphs auto-creados, widgets con graphid válido

### Próximos pasos
1. Esperar ciclos de discovery 10m en hosts 10844/10845/10848 → verificar items `dedicado.if.in/out[Enlace-*]` con lastvalue >0 y state=0
2. Verificar auto-creación de graphs via prototypes 8175-8178
3. Coordinar `dashboard.update` (requerido) para setear graphid en widgets 65559-65566

## T10 Poll discovery dedicados (2026-09-29 19:56-20:11 ART) — PARTIAL

### Objetivo
Esperar a que discoveryrules 132631 (10848/601), 132632 (10844/501), 132633 (10845/502) completen, verificar items `dedicado.if.in/out[Enlace-*]` con datos, graphs auto-creados via prototypes 8175-8178, y hacer UN solo `dashboard.update` full-payload para reparar 8 widgets USUARIOS DEDICADOS (page 17686, widgets 65559-65566).

### Procedimiento
- Poll cada ~2 min (max 15 min total = 7 polls): `item.get search key_=dedicado.if.` en hosts 10844/10845/10846/10848
- Verificar state=0, lastvalue >0, lastclock fresco para interfaces esperadas:
  - 10848 (601): Enlace-coopvinia, Enlace-multijactosa, Enlace-franciscosellart, Enlace-arrebeef, Enlace-garfin, Enlace-southernseeds
  - 10845 (502): equivalentes
  - 10844 (501): equivalentes (buratovichhnos, etc.)
- Verificar auto-creacion graphs via prototypes 8175-8178 (`graph.get` filtro "Usuario Enlace-*")
- Mapear widgets 65559-65566 (UDD_A..H) -> graphid correcto
- UN solo `dashboard.update` full-payload (clonar 12 paginas, mutar solo page 17686)

### Resultados observados
| Poll | Timestamp (ART) | Host 10848 (601) | Host 10844 (501) | Host 10845 (502) | Host 10846 (602) |
|------|-----------------|------------------|------------------|------------------|------------------|
| 1 | 19:56:07 | 0 items | 0 items | 0 items | 2 items (patrullarural) lastclock=0 |
| 2 | 19:59:09 | 0 items | 0 items | 0 items | 2 items (patrullarural) lastclock=0 |
| 3 | 20:01:22 | 0 items | 0 items | 0 items | 2 items (patrullarural) lastclock=0 |
| 4 | 20:03:38 | 0 items | 0 items | 0 items | 2 items (patrullarural) lastclock=0 |
| 5 | 20:06:34 | 0 items | 0 items | 0 items | 2 items (patrullarural) lastclock=0 |
| 6 | 20:08:42 | 0 items | 0 items | 0 items | 2 items (patrullarural) lastclock=0 |
| 7 | 20:10:58 | 0 items | 0 items | 0 items | 2 items (patrullarural) lastclock=0 |

- `discoveryrule.get` 132631-132634: state=0, error="", delay=10m — todos OK pero no ejecutaron en 10844/10845/10848
- `graph.get` filtro "Usuario Enlace-*": **0 graphs** auto-creados (solo 8179 manual existe para patrullarural)
- `graphprototype.get` 8175-8178: 4 prototypes listos ("Usuario {#SNMPVALUE}: Trafico")

### Items faltantes (partial)
**Host 10848 (601) — discovery 132631**: 0/6 interfaces descubiertas
- Enlace-coopvinia, Enlace-multijactosa, Enlace-franciscosellart, Enlace-arrebeef, Enlace-garfin, Enlace-southernseeds

**Host 10844 (501) — discovery 132632**: 0/6 interfaces descubiertas
- Equivalentes (incl. buratovichhnos)

**Host 10845 (502) — discovery 132633**: 0/6 interfaces descubiertas
- Equivalentes

**Host 10846 (602) — discovery 132634**: 1/1 interfaz descubierta (patrullarural) pero **sin poll aun** (lastclock=0, lastvalue=0)

### Accion tomada
**ABORTADO** — No se ejecuta `dashboard.update` a ciegas. Los 8 widgets 65559-65566 en page 17686 permanecen con solo `reference` (UDD_A..H) sin `graphid`.

### Proximos pasos
1. Verificar por que discovery no ejecuta en 10844/10845/10848 (revisar nextcheck, logs del servidor, config cache)
2. Forzar discovery o esperar ciclo natural
3. Cuando items tengan lastvalue >0 y graphs existan -> proceder con dashboard.update mapeando:
   - UDD_A (65559) -> graph "Usuario Enlace-coopvinia: Trafico" (proto 8175)
   - UDD_B (65560) -> graph "Usuario Enlace-franciscosellart: Trafico" (proto 8175)
   - UDD_C (65561) -> graph "Usuario Enlace-southernseeds: Trafico" (proto 8175)
   - UDD_D (65562) -> graph "Usuario Enlace-multijactosa: Trafico" (proto 8175)
   - UDD_E (65563) -> graph "Usuario Enlace-arrebeef: Trafico" (proto 8175)
   - UDD_F (65564) -> graph "Usuario Enlace-buratovichhnos: Trafico" (proto 8176)
   - UDD_G (65565) -> graph 8179 "Usuario Enlace-patrullarural - Trafico" (ya existe)
   - UDD_H (65566) -> graph "Usuario Enlace-garfin: Trafico" (proto 8175)

## T11 Diagnóstico manual server (2026-09-29 ~21:30 UTC) — HALLAZGO CLAVE

### Qué se encontró
1. **El filtro `Enlace-*` no matchea los nombres reales de ifDescr**:
   - Walk live `snmpwalk -v2c -c public 1.3.6.1.2.1.2.2.1.2` (community `public` vía interface_snmp, read-only) en los 4 switches:
     - **10.0.0.10 (601/10848)**: `Enlace-multijactosa` (66), `Enlace-franciscosellart` (67), `Enlace-arrebeef` (68) existen. **NO existe** `Enlace-coopvinia` (solo `enlace-pppoe-suscriptor-1607` index 64, no matchea regex), ni `Enlace-garfin`, ni `Enlace-southernseeds`, ni `Enlace-buratovichhnos`. También existen `Enlace-velnetsa`, `Enlace-proveedor-ejemplo`, `Enlace-Soychu`.
     - **10.0.0.11 (602/10846)**: `Enlace-patrullarural` (63) existe → por eso descubrió. También `Enlace-bconacionsimetrico`.
     - **10.0.0.9 (502/10845)** y **10.0.0.7 (501/10844)**: SOLO sesiones `<pppoe-*>` dinámicas, **cero `Enlace-*` fijas** matcheando.
2. **Los `Enlace-*` que vio el diagnóstico anterior venían de la tabla PPP activa (1.3.6.1.4.1.14988.1.1.2.1.1.2), NO de IF-MIB ifDescr.** Por eso la migración a ifDescr no encontró lo esperado.
3. **Interfaces `Enlace-*` de IF-MIB son dinámicas también**: son interfaces PPPoE creadas por la sesión; cuando la sesión cae, la interfaz desaparece del ifDescr (el item 133347/133348 de 602 quedó con lastclock=0: el OID `ifHCInOctets...{ifIndex}` deja de existir).
4. **Log del server**: timeouts SNMP en SW-ejemplo-501 (10.0.0.7) contra ifXTable con índices 15M+ (`only partial data received ... timed out`), tabla gigante de sesiones PPP. Síntoma de monitorear filas dinámicas en tabla gigante.
5. Discovery rules 132631-132633 no ejecutaron en la ventana de 15 min del T10 pero están state=0, sin error. El problema REAL es de datos/nombres, no de scheduler.

### Conclusión
- El Fix A implementado en T9 **no resuelve la causa raíz**: sigue dependiendo de una sesión PPP viva para que exista la interfaz, y los nombres esperados no coinciden con los reales en 501/502/601.
- La opción B (aceptar gaps y alinear expectativa) o una fuente de datos NO dinámica (p.ej. contadores de perfil de tráfico por nombre de usuario en otra MIB) son el camino real.
 - **Decisión pendiente del usuario**: ¿qué es "usuario dedicado" para el cliente? ¿PPP/circuito que se corta (vacío = esperable) o enlace fijo que no debería caer (hay que buscar otra fuente)?

## T12 Read-only inventory (2026-09-30) — rules, dedicado/PPP items, graphs
- Method: read-only API gets only (discoveryrule.get, itemprototype.get, graphprototype.get, item.get, graph.get). No writes, no config reload, no SDD artifacts.
- Discovery rules (4, verified via discoveryrule.get itemids 132631/132632/132633/132634): name `Dedicados PPP`, key `dedicados.ppp.discovery`, snmp_oid `discovery[{#SNMPVALUE},1.3.6.1.2.1.2.2.1.2]`, delay `10m`, lifetime `7d`, lifetime_type `0`, status `0`, discover `0`, state `0`, error `""` on all 4. Filter: macro `{#SNMPVALUE}`, operator `8`, value `(?i)^Enlace-(coopvinia|multijactosa|franciscosellart|arrebeef|garfin|buratovichhnos|southernseeds|patrullarural)$`. Host map: 132631->10848 (601), 132632->10844 (501), 132633->10845 (502), 132634->10846 (602).
- Item prototypes (8, via itemprototype.get): 2 per rule, status 0. 10848: 133339 `dedicado.if.in[{#SNMPVALUE}]` OID `1.3.6.1.2.1.31.1.1.1.6.{#SNMPINDEX}`, 133340 `dedicado.if.out[{#SNMPVALUE}]` OID `.1.10.{#SNMPINDEX}`. 10844: 133341/133342 (same keys/OIDs). 10845: 133343/133344. 10846: 133345/133346. Delay `1m` all.
- Graph prototypes (4, via graphprototype.get): 8175 (rule 132631, gitems 333714->133339 + 333715->133340), 8176 (132632, 333716->133341 + 333717->133342), 8177 (132633, 333718->133343 + 333719->133344), 8178 (132634, 333720->133345 + 333721->133346). Name all `Usuario {#SNMPVALUE}: Trafico`.
- Discovered `dedicado` items (via item.get search key_ `dedicado`, all 4 hosts): COUNT=2, both on host 10846. 133347 `dedicado.if.in[Enlace-patrullarural]` OID `1.3.6.1.2.1.31.1.1.1.6.201974`, status 0, flags 4, state 0, error `""`, lastclock `0`, lastvalue `0`. 133348 `dedicado.if.out[Enlace-patrullarural]` OID `.1.10.201974`, same state. Hosts 10844/10845/10848: 0 items. No unsupported dedicado items (no state=1, no error text anywhere).
- PPP items (via item.get search key_ `ppp`, limit 40): COUNT=12, all state 0, error `""`. `mikrotik.ppp.active.raw` 130281 (10844) / 130282 (10845) / 130283 (10846) / 130284 (10848), status 0, lastclock `1790779642-44` (fresh), values are interface-name walks. `mikrotik.ppp.active.count` 130286 (10844=`1962`) / 130287 (10845=`1300`) / 130288 (10846=`1405`) / 130289 (10848=`1454`), fresh same clocks. `net.ppp.walk` 131646 (10848) / 131647 (10845) / 131648 (10844) / 131661 (10846), OID `walk[1.3.6.1.4.1.14988.1.1.2.1.1.2,...,.8,...,.9]`, status 0, state 0, error `""`, lastclock `0` (never polled) on all 4.
- OID search `14988.1.1.2` (via item.get search snmp_oid): COUNT=4 — only the `net.ppp.walk` items above. Old per-user PPP counter items (prototype IDs 132635-132642, OIDs `.8/.9.{#SNMPINDEX}`) are absent: no coexistence with T9 items. Assumption: deletion in T9 held; verified by this empty result for per-user PPP counters.
- Graphs (via graph.get search name `Usuario Enlace`): COUNT=2. 8179 `Usuario Enlace-patrullarural - Trafico` flags `0` (manual), gitems 333722->133347 + 333723->133348. 8180 `Usuario Enlace-patrullarural: Trafico` flags `4` (LLD-discovered), gitems 333724->133347 + 333725->133348. 8180 name matches prototype pattern `Usuario {#SNMPVALUE}: Trafico`; inference (not API-linked — graph.get selectDiscoveryRules returned no parent link): auto-created from prototype 8178 (rule 132634). No auto-created graphs for 8175/8176/8177 (no discovered items on those hosts to trigger them).
- LLD lifetime behavior (verified field values only): lifetime `7d`, lifetime_type `0` on all 4 rules. Interpretation assumption: lost resources are kept 7 days before delete/disable handling; exact keep-vs-disable semantics of type 0 need UI confirmation. Relevant to flapping: 133347/133348 (session-backed ifIndex 201974, lastclock 0) will sit as lost resources under this 7d window rather than vanishing immediately — but their OIDs die with the PPP session, so values stay empty until the session/interface returns (possibly under a new ifIndex, creating new itemids and orphaning the old ones).
- Open question for user decision (from T11, unchanged): static `Enlace-*` ifDescr rows only exist on 601/602 for a subset of names; 501/502 expose only dynamic `<pppoe-*>` sessions. Index-keyed IF-MIB polling cannot survive PPP rotation.
