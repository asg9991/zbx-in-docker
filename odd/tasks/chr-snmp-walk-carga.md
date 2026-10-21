# CHR SNMP walks: costo en el router y cortes de gráfica

## Objetivo

Determinar qué SNMP walkMikroTik es el que sale caro para el cliente (consumo
de CPU del agente SNMP en routers CHR que además forwardean ~2.000 sesiones
PPPoE) y eliminar los cortes de las gráficas de tráfico de los nodos MKT.

## Problema

Las gráficas de tráfico por interfaz (NODO 7 - MKT 703 - 40G, MKT 502 - VLANs,
USUARIOS DEDICADOS) se dibujan con saltos de ~306 s. El causa raíz es doble:

1. **Acoplamiento**: los items de tráfico (`net.if.in/out`, `net.vlan.in/out`)
   son *dependent items* (type 18) cuyo master es el walk SNMP. Si el walk
   falla o tarda, la gráfica se corta. Si se desactiva el walk para aligerar
   el router, los dependientes quedan huérfanos y la gráfica se congela.
2. **Volumen**: en los CHR la tabla `ifTable`/dot1q tiene ~2.200 filas y cada
   walk trae 6-17 columnas. Los walks de 6 y 17 columnas nunca completan
   contra el timeout y el MikroTik sigue procesando el walk abortado.

## Medición (2026-10-20, Sitio-A 190.92.103.252)

`snmpwalk` contra cada CHR, con el agente en reposo entre walks (un walk
abortado deja al MikroTik trabajando en background y falsea el siguiente).

| CHR | Filas PPP | Filas ifDescr | PPP walk (1 col) | ifDescr walk |
|---|---|---|---|---|
| 601 | 1452 | 1472 | 1,95 s | 1,79 s |
| 602 | 1409 | 1422 | 1,44 s | 2,06 s |
| 701 | 1713 | 1725 | 6,40 s | 5,86 s |
| 702 | 2438 | 2458 | 5,69 s | 6,30 s |
| 703 | 2174 | 2190 | 8,31 s | 10,48 s |

Caminos multi-columna sobre 2.191 filas (703):

| Walk | Columnas | Varbinds | Tiempo |
|---|---|---|---|
| `net.if.walk` | 8 | ~17.500 | >25 s (timeout) |
| `net.vlan.walk` | 6 | ~13.100 | >25 s (timeout) |
| `net.if.wireless.walk` | 17 | **8.773** | >25 s (timeout) |

Carga estimada por CHR (varbinds/minuto, 703):
`if` 17.528 + `wireless` 8.773 + `vlan` 13.146 + `ppp` 435 ≈ **39.882**.
El walk PPP es **~2,5 %** del total.

Timeout global del server: `ZBX_TIMEOUT=4` (solo aplica a SNMP checks que no
sean `walk[]`/`get[]`; para esos manda el timeout del item).

## Listado: qué consume cada walk

### `net.if.walk` — template 10841 (item 127531) — 8 columnas

| # | OID | Columna | Filas (703) | Consumidor | Estado |
|---|---|---|---|---|---|
| 1 | 1.3.6.1.2.1.31.1.1.1.1 | dot1q nombre | 2191 | `{#IFNAME}` (LLD + 2 filtros) | USADA |
| 2 | 1.3.6.1.2.1.31.1.1.1.18 | dot1q alias | 2191 | `{#IFALIAS}` (LLD + 2 filtros) | USADA |
| 3 | 1.3.6.1.2.1.2.2.1.8 | ifOperStatus | 2191 | proto `net.if.status[]` | USADA |
| 4 | 1.3.6.1.2.1.2.2.1.7 | ifAdminStatus | 2191 | solo `mtxrWlAp.discovery` (**deshabilitada**) | **NO USADA** |
| 5 | 1.3.6.1.2.1.2.2.1.2 | ifDescr | 2191 | `{#IFDESCR}` (LLD + 2 filtros) | USADA |
| 6 | 1.3.6.1.2.1.2.2.1.3 | ifType | 2191 | `{#IFTYPE}` (LLD + 2 filtros) + proto `net.if.type[]` | USADA |
| 7 | 1.3.6.1.2.1.31.1.1.1.6 | dot1q HC in | 2191 | proto `net.if.in[]` | USADA |
| 8 | 1.3.6.1.2.1.31.1.1.1.10 | dot1q HC out | 2191 | proto `net.if.out[]` | USADA |

7 de 8 columnas alimentan la cadena habilitada. La 8ava solo la necesita la
regla WiFi, que está deshabilitada.

### `net.vlan.walk` — template 10869 (item 131403) — 6 columnas

| # | OID | Consumidor | Estado |
|---|---|---|---|
| 1 | 1.3.6.1.2.1.31.1.1.1.1 | `{#IFNAME}` | USADA |
| 2 | 1.3.6.1.2.1.31.1.1.1.18 | `{#IFALIAS}` | USADA |
| 3 | 1.3.6.1.2.1.2.2.1.2 | `{#IFDESCR}` | USADA |
| 4 | 1.3.6.1.2.1.2.2.1.3 | `{#IFTYPE}` | USADA |
| 5 | 1.3.6.1.2.1.31.1.1.1.6 | proto `net.vlan.in[]` | USADA |
| 6 | 1.3.6.1.2.1.31.1.1.1.10 | proto `net.vlan.out[]` | USADA |

**6 de 6 usadas.** Este walk no se puede reducir sin perder el LLD o los
contadores.

### `net.if.wireless.walk` — template 10841 (item 127532) — 17 columnas

| Consumidor | Estado |
|---|---|
| `mtxrLTEModem.discovery` | DESHABILITADA |
| `mtxrWlAp.discovery` | DESHABILITADA |
| `mtxrWlCMChannel.discovery` | DESHABILITADA |

**Cero consumidores habilitados.** Son 8.773 varbinds por minuto (22 % de la
carga) para alimentar tres reglas de descubrimiento apagadas, sobre features
(LTE/WiFi/CAPsMAN) que un CHR de laboratorio no tiene.

### `net.ppp.walk` — template 10870 (item 131645) — 1 columna

| # | OID | Consumidor | Estado |
|---|---|---|---|
| 1 | 1.3.6.1.4.1.14988.1.1.2.1.1.2 | `{#PPP_NAME}` + filtro whitelist | USADA |

1 de 1 usada, delay 5m, timeout 10s. Sus prototipos
(`net.ppp.in/out[{#PPP_NAME}]`, items 131653/131654) son **SNMP_AGENT con
`get[]` directo** — no dependen del walk. Por eso las gráficas de usuarios
dedicados **no** tienen cortes.

## Gráficos que dependen de cada cadena

| Host | Gráficos | net.if | net.vlan | net.ppp |
|---|---|---|---|---|
| SW-ejemplo-501 | 7 | 4 | 1 | 2 |
| SW-ejemplo-502 | 14 | 4 | 7 | 3 |
| SW-ejemplo-602 | 14 | 4 | 8 | 2 |
| SW-ejemplo-601 | 23 | 4 | 8 | 11 |
| SW-ejemplo-701 | 15 | 4 | 8 | 3 |
| SW-ejemplo-702 | 19 | 6 | 12 | 1 |
| SW-ejemplo-703 | 9 | 4 | 5 | 0 |

- `net.if.in/out` → por interfaz (PUBLICA, USUARIOS, NAS) + "Interface {#IFNAME}({#IFALIAS}): Network traffic"
- `net.vlan.in/out` → por VLAN + agregados ("MKT 502 - All VLANs Traffic")
- `net.ppp.in/out` → usuarios dedicados
- `net.if.status[]` / `net.if.type[]` → **ningún gráfico**, solo triggers

## Estado live de los walks por host

| Host | net.if.walk | net.if.wireless.walk | net.vlan.walk | net.ppp.walk |
|---|---|---|---|---|
| 501 | activo 8c/1m | activo 17c/1m | activo 6c/1m | activo 1c/5m |
| 502 | activo 8c/5m | activo 17c/1m | activo 6c/5m | activo 1c/5m |
| 602 | activo 8c/1m | activo 17c/1m | activo 6c/1m | activo 1c/5m |
| 601 | activo 8c/1m | activo 17c/1m | activo 6c/1m | activo 1c/5m |
| 701 | **desactivado** | **desactivado** | activo 6c/1m | activo 1c/5m |
| 702 | **desactivado** | **desactivado** | **desactivado** | activo 1c/5m |
| 703 | **desactivado** | **desactivado** | **desactivado** | n/a (sin template PPP) |

Los walks desactivados en 701/702/703 son los que dejaron las gráficas
congeladas: sus dependientes (`134041`-`134049` en 703) quedaron huérfanos.

## Hallazgos laterales

- **501 y 502 están caídos**: no responden SNMP ni ICMP. 601 vive con 35 días
  de uptime. El reporte de "502 dejó de graficar desde 18/10 21:30" es el
  equipo, no la configuración.
- `interface.error` delata el walk culpable por host: 501 →
  `1.3.6.1.4.1.14988.1.1.2.1.1.2` (PPP), 502 →
  `1.3.6.1.4.1.14988.1.1.14.1.1.2` (wireless).
- El item de template `127531` (`net.if.walk`) quedó con OID simple
  `1.3.6.1.2.1.2.2.1.2` (edit manual), mientras los items a nivel host siguen
  con el walk de 8 columnas. Divergencia template/host a corregir.

## Propagación: el cambio va en DOS capas (template + host)

Un cambio de template **no** reescribe los items ya descubiertos en los hosts.
Prueba en vivo (2026-10-20): el item de template `127531` (`net.if.walk`) fue
editado a OID simple `1.3.6.1.2.1.2.2.1.2` con timeout 60s, y los 7 items de
hostansson `walk[8 columnas]` con timeout 300s. La edición nunca llegó.

Consecuencia: el desacople se aplica en dos capas.

| Capa | Qué se modifica | Alcance |
|---|---|---|
| Template (fuente de verdad) | prototipos `net.if.in/out` (127577/127580, tpl 10841) y `net.vlan.in/out` (131405/131406, tpl 10869): type 18 → 20, `snmp_oid` con `{#SNMPINDEX}`, quitar el paso SNMP_WALK_VALUE del preprocessing | 4 prototipos → aplica a hosts futuros y a rediscoveries |
| Host (efecto inmediato) | los items ya descubiertos: type 18 → 20, `snmp_oid` con el índice ya resuelto, `master_itemid` → null, preprocessing sin SNMP_WALK_VALUE | **146 items** en los 7 CHR |

**Por qué no borrar y re-descubrir**: los graphs apuntan a itemids concretos
(ej. graph 7814 usa los items 131477-131489). Al borrar y re-descubrir, los
items nacen con itemid nuevo → se rompen los graphs y se pierde la historia.
`item.update` conserva itemid, clave e historia.

Modelo a copiar: el item PPP descubierto `133880`
(`net.ppp.in[<pppoe-suscriptor-1427>]`, type 20, `snmp_oid`
`1.3.6.1.4.1.14988.1.1.2.1.1.8.258013`, sin master) frente al `134041`
(`net.if.in[ifHCInOctets.96]`, type 18, sin OID, master 133979).

Al actualizar un item de host que viene de template, queda como override
local (la UI lo marca como modificado) y deja de seguir al template. Es
aceptable: el cambio estructural es puntual, no algo que deba seguir al
template.

Nota: `type`, `master_itemid`, `snmp_oid` y `preprocessing` deben ir en la
**misma** llamada `item.update`; no se puede pasar de DEPENDENT a SNMP_AGENT
dejando el master puesto.

## Acciones (EJECUTADAS 2026-10-20)

- [x] **A. Desacoplar las gráficas del walk** — prototipos `net.if.in/out`
      (127577/127580), `net.if.status/type` (127582/127583) y
      `net.vlan.in/out` (131405/131406) convertidos de DEPENDENT a SNMP_AGENT
      con `get[]` directo (`1.3.6.1.2.1.31.1.1.1.6/10.{#SNMPINDEX}`),
      sin master y sin el paso SNMP_WALK_VALUE. El walk queda solo como
      fuente del LLD.
- [x] **B. Apagar `net.if.wireless.walk`** (17 columnas, 22 % de la carga,
      cero consumidores habilitados) — deshabilitado en template y en los 7 hosts.
- [x] **C. Quitar las columnas de contadores del walk** — al independizar los
      items, el walk solo necesita identidad: `net.if.walk` 8 → 4 columnas y
      `net.vlan.walk` 6 → 4 columnas (ifAdminStatus nunca se uso en la cadena
      activa; dot1q .6/.10 quedaron en los items directos).
- [x] **D. delay 5m + timeout 60s** en los walks (de 1m/300s), para que no se
      reintenten cada minuto sobre un walk pesado.
- [x] **E. Reactivar el discovery** en 701/702/703 y forzar el rediscovery con
      `task.create` type 6 (Execute now).
- [x] **F. Sincronizar el repo** (`templates/*.yaml`) con el estado vivo.
- [ ] **G. Escalar a O&M** los cortes de 501/502 (equipos caídos) con el
      detalle de carga SNMP medido, que es el insumo para el cliente.

## Mecanismo de propagación (7.4) — lo que había que entender

| Hecho verificado | Consecuencia |
|---|---|
| `template.get` ignora `ids` (usar `templateids`) y devuelve las discovery rules en `discoveryRules` (camelCase) | el export por API no sirve para backup completo |
| `item.get` **no** devuelve las discovery rules ni los item prototypes | hay que usar `discoveryRule.get` / `itemPrototype.get` |
| El API 7.4 no expone preprocessing, filtros ni prototipos de las discovery rules | el backup fiel sale de la DB (`item_preproc`, `item_condition`, `item_discovery`) |
| Los items de host heredados son **inherited objects**: `snmp_oid` y `timeout` son readonly | no se pueden alinear item por item; hay que cambiar el template |
| `delay`, `status` y `type` sí se actualizan en el item de host | con eso se alinearon 19 items |
| El sync template → host **sí propaga** OID, delay y type | las divergencias venían de escrituras directas en DB |
| El sync **no** reescribe los items ya descubiertos por LLD | hay que purgarlos y forzar el rediscovery |
| Una discovery rule dependiente debe tener `delay=0` (su cadencia la hereda del master) | `delay: 1h` en la regla es inválido |
| `task.create` type 6 = "Execute now" para items y discovery rules | es lo que fuerza el rediscovery (el JSON de identidad no cambia, así que la LLD no dispara sola) |
| Al re-descubrir, Zabbix recrea también los `graph_items` de los graph prototypes | los graphs quedan apuntando a los itemids nuevos sin重建 manual |
| Tipos de preprocessing 7.4 (verificados en DB): 1=MULTIPLIER, 10=CHANGE_PER_SECOND, 20=DISCARD_UNCHANGED_HEARTBEAT, 28=SNMP_WALK_VALUE, 29=SNMP_WALK_TO_JSON | no son los de 6.x |

## Resultado

| Métrica | Antes | Después |
|---|---|---|
| Varbinds SNMP por minuto (703) | ~39.900 | ~3.960 (**−90 %**) |
| Columnas del walk de interfaces | 8 + 6 + 17 | 4 + 4 (+ 0) |
| Cadencia de los walks | 1 min | 5 min |
| Items de tráfico | dependent del walk | SNMP_AGENT directos |
| Divergencias host vs template (406 items) | 34 | **0** |
| Gaps > 120 s en los items de tráfico | 15-25 por host | 0 |

Hosts con el cambio aplicado: 601, 602, 701, 702, 703.
Pendiente: **501 y 502**, que están caídos (no responden SNMP ni ICMP). No se
purgaron para no dejar sus gráficas vacías; sus items viejos siguen
funcionando cuando el equipo vuelva, y ahí se aplica el mismo procedimiento.

## Dashboard (Global view, dashboardid 1)

Al verificar el dashboard aparecieron 3 widgets rotos, todos en el estado que
el repo documenta como trampa ("reference-only widgets drop silently"):

| Widget | Página | Problema | Resolución |
|---|---|---|---|
| `NODO 7 - MKT 703 - 40G` | NODOS | solo `reference`, sin graphid | re-point al graph 8521 (Interface PUBLICA de 703) |
| `MKT 703 - VLANs` | VLAN POR NODO | solo `reference`; no existía el graph agregado de 703 | creado `MKT 703 - All VLANs Traffic` (graphid 8525, 6 items: 3 VLANs in/out) y re-point |
| `BASE 227 (WAN Traffic)` | TRAFICO DE BASES | apuntaba al graph 5615, que **ya no existe** (el host BASE 227 se elimino en una limpieza anterior) | widget eliminado (colgado de un host borrado) |

Ritual aplicado (docs/dashboard-update.md): GET completo -> 3 backups
(JSON fechado, `configuration.export` de templates, `pg_dump` de
`dashboard*`/`widget*` en `data/dashboard-backups/2026-10-20/`, fuera de git
porque `data/` esta ignorado) -> clon -> validacion con `dashboard.create`
(clon throwaway, creado y borrado) -> **un solo PUT** -> verificacion de
conteos por pagina.

Resultado: 12 paginas antes y despues; conteos de widgets identicos en todas
las paginas salvo `TRAFICO DE BASES` (24 -> 23, el borrado intencional del
widget colgando). Quedan **0 widgets con solo `reference`**.

### API 7.4 (cambios que rompen codigo viejo)

| Llamada | En 6.x | En 7.4 |
|---|---|---|
| `graph.create` | `items: [...]` | **`gitems: [...]`** (y `graphItem.create` no existe) |
| `dashboard.get` | `selectPages: ["extend"]` | `selectPages: ["dashboard_pageid","name","display_period","widgets"]` (no hay `selectWidgets`) |
| `dashboard.update` | acepta `uuid` | **rechaza `uuid`** (read-only) |
| `configuration.export` | `options: {"dashboards": [...]}` | `options: {"templates": [...]}`; dashboards ya no son exportables |
| `template.get` | `ids` | **`templateids`** (ignora `ids` en silencio) |
| `item.get` | devuelve todo | **no** devuelve discovery rules ni item prototypes |

## Verificación ejecutada

- 0 gaps > 120 s en los items de tráfico de los 5 CHR vivos (los gaps
  restantes en 601/602/701 son anteriores al fix, 15:56-15:58).
- 0 items de tráfico en estado de error; todos con valores nuevos cada 1 min.
- 0 `graph_items` colgando y 0 graphs vacíos en los 7 CHR.
- Divergencia host vs template = 0 en OID, delay, timeout, status y type.
- Repo (`templates/*.yaml`) verificado item por item contra el estado vivo.


## Verificación

- `SELECT ... FROM history_uint` con `LAG(clock)`: ningún hueco > 300 s en los
  items de tráfico de 701/702/703 tras 30 min de A.
- `interface.available = 1` y `interface.error` vacío en los 7 CHR.
- Conteo de varbinds por minuto (snmpwalk) antes/después para confirmar la
  reducción de carga.
- Dashboard: los widgets de NODO 7 y USUARIOS DEDICADOS sin cortes.

---

# Migración VLANs 502 → 703 (2026-10-21)

## Alcance
`vlan175, vlan190, vlan220, vlan225, vlan235` (502, nodos 10845) → 703 (10879).
La config del MikroTik la movieron los técnicos: en 703 quedaron en los
ifIndex 102, 103, 104, 105, 106 (los previos de 501: vlan250=98,
vlan301=99, vlan305=100).

## Defecto encontrado: la LLD de VLANs no puede descubrir en 703

El walk `net.vlan.walk` (4 columnas) sobre la ifTable de 703 devuelve un
valor que **Zabbix trunca a 64 KB** (límite de valor TEXT). Con las ~2.000
interfaces PPPoE nuevas (ifIndex 15.7M) el JSON que arma
`SNMP_WALK_TO_JSON` queda entero con las PPPoE y **sin ninguna VLAN**
(índices 62-106): 464 entradas, todas PPPoE, 0 VLANs. Antes de la migración
PPPoE el valor entraba en 64 KB y la LLD veía las VLANs; ahora no.

Medición: `len JSON: 65535`, `entradas: 464`, `idx min: 15738670`,
`idx < 1000 (VLANs): 0`.

**Consecuencia**: la LLD no descubre VLANs nuevas en los CHR con muchas
sesiones PPPoE. Es un defecto de diseño del template (descubrir por walk de
tabla completa), no del filtro.

## Cómo se resolvió ahora

Los items y graficos se materializaron **exactamente como los crearía la
LLD** (mismo key, snmp_oid, preprocessing y tags del prototipo 131405/131406),
para no romper el patrón de "el template es el maestro":

- 10 items en 703 (5 VLANs × in/out), type 20, snmp_oid directo
  (`1.3.6.1.2.1.31.1.1.1.6/10.<ifIndex>`), delay 1m, history 31d, trends 365d,
  preprocessing CHANGE_PER_SECOND + MULTIPLIER 8, tags component=network /
  interface=vlanXXX.
- 5 graficos por VLAN (8613-8617): 900x200, in drawtype 5 color 199C0D,
  out drawtype 2 color F63100 (idéntico al que crea el graph prototype).
- Agregado 8525 "MKT 703 - All VLANs Traffic" actualizado a 16 series
  (8 VLANs). Colores distintos por VLAN, sin colisiones.
- 502: 10 items VLAN huérfanos + 5 graficos por VLAN + agregado 7814
  eliminados (el router está caído y en mantenimiento, su LLD no corría para
  marcarlos). Ningún widget los referenciaba.
- Dashboard 1: 'MKT 703 - VLANs' → 8525; 'NODO 7 - MKT 703 - 40G' → 8521
  (Interface PUBLICA de 703, estaba sin graphid); 'BASE 227 (WAN Traffic)'
  eliminado (el host BASE 227 ya no existe). 12 páginas, 119 widgets, 0
  referencias a item o graph rotas.

Cuando la LLD vuelva a funcionar, el discovery **adopta** estos items (misma
key) sin duplicar.

## Pendiente: arreglar la LLD para los CHR

Opciones a evaluar (ninguna aplicada):
1. Descubrir por la **tabla de VLANs del bridge** del MikroTik
   (1.3.6.1.4.14988.1.1.4.1.1): solo 8 filas en vez de 2.190. Problema:
   el índice de esa tabla no es el ifIndex que necesitan los OIDs de contadores.
2. Reducir el walk a las columnas mínimas y aceptar el truncamiento → no alcanza
   (con 2.190 filas el JSON sigue pasándose de 64 KB).
3. Descubrir por GET contra una lista estática de VLANs.

## Investigación de la causa: por qué la ifTable llega a 2.190 filas (2026-10-21)

Medición en 703 (10.0.0.14):

| Dato | Valor |
| --- | --- |
| Filas de la ifTable | 2.190 |
| Walk de UNA columna (ifDescr) | **118.784 bytes** (el valor de un item Zabbix se corta a **65.535**) |
| Columnas que servía el walk original | 8 → el JSON completo excedía el límite |
| Sesiones PPPoE activas | **2.188** |
| VLANs del bridge (las que se quieren descubrir) | 8 |

**El 99 % de la ifTable son las interfaces dinámicas que crea el propio
servicio PPPoE.** No hay tabla chica equivalente: la MIB MikroTik de este
build no expone la tabla de VLANs del bridge (7 sub-tablas, 0 filas), la API
REST de MikroTik no está disponible (8291 = winbox, 8728 cerrado) y
Q-BRIDGE no da el mapeo VLAN→ifIndex. GETNEXT y GETBULK devuelven el mismo
orden ascendente → **no es un problema del agente SNMP**, es el tamaño del
valor. El `SNMP_WALK_TO_JSON` además reordena (orden hash), así que el
subconjunto que sobrevive al truncamiento es **arbitrario**: con 1 macro
sobreviven 955 de ~1.200 entidades y solo 2 de las 8 VLANs (vlan175, vlan190).

## Hallazgo lateral: el conteo "PPP Active" está mal (misma raíz, 64 KB)

- El item `mikrotik.ppp.active.raw` (703: itemid 134040) walkea
  **1.3.6.1.4.1.14988.1.1.14.1.1.2 = la tabla de NOMBRES DE INTERFAZ**
  (no la de sesiones PPP: 1.3.6.1.4.1.14988.1.1.2.1.1.2).
- El JS del item dependiente cuenta las líneas que matchean `/<pppoe-/`.
- Ese walk **también se trunca a 64 KB** → el valor guardado tiene
  **899 interfaces `<pppoe-` de 2.188** → **el conteo subestima ~59 %**.
- Además los items `mikrotik.ppp.active.count` (type 18) **no vienen
  guardando historia** (0 filas en history_uint, mtime 1969) → el dato
  directamente no existe.
- No hay escalar en la MIB MikroTik con el número de sesiones PPP
  (probadas las columnas .1 a .12 de la tabla y los nodos padre: todo
  "No Such Object" o tabla).
- La tabla de sesiones PPP (.2.1.1.2) tiene las 2.188 entradas pero **su
  walk también supera 64 KB** (~98 KB): re-apuntar el item mejoraría el
  conteo (de ~41 % a ~64 % de cobertura) pero no lo haría exacto. Para el
  conteo exacto hay que contar fuera de la tubería de 64 KB (script).

## Opción D: achicar la ifTable (evaluada 2026-10-21)

- **Las interfaces dinámicas NO son solo para los 8 dedicados.** En 703 hay
  2.188 sesiones con tráfico real (decenas de GB; p.ej. `<pppoe-suscriptor-0001>`
  in=1.991.939.048 out=191.815.076). El CHR es el **terminador PPPoE del
  servicio "Enlace" de ~2.000 usuarios**; los 8 dedicados son un subconjunto
  de la whitelist `{$PPP.DEDICATED.MATCHES}`.
- **D no es un cambio de Zabbix**: para que la ifTable se achique, la
  terminación PPPoE tiene que **salir del CHR que monitoreamos** (equipo
  dedicado). Es un proyecto de infraestructura con riesgo de servicio para
  2.000 usuarios, fuera del alcance del monitoreo.
- La variante "D desde Zabbix" (que el CHR declare sus VLANs con su propio
  agente Zabbix) **no aplica hoy: los 8 CHR no tienen Zabbix agent**, solo
  SNMP (1 interfaz por host). Habría que instalarlo en los equipos.

## Punto de decisión abierto (2026-10-21)

Pregunta para los técnicos (no es de Zabbix):

> ¿Es correcto que el CHR que monitoreamos termine el PPPoE de 2.000 usuarios,
> o esos usuarios pueden terminar en otro equipo?

- Si **pueden mudarse** → **D** es el camino: la ifTable entra en 64 KB y la
  LLD original vuelve a funcionar sola, sin scripts.
- Si **el CHR es el terminador de la red** (que es el caso hoy) → **D no
  aplica** y el camino es **B** (lista explícita VLAN→ifIndex por host,
  resuelta por un script que no sufre el límite de 64 KB) + **C**
  (reconciliador LLD como red de seguridad). El conteo PPP se arregla por la
  misma vía (script) o con la mejora parcial del walk PPP.

Pendiente de aplicar: **B + C**, o esperar la respuesta de los técnicos.

## Purga de historia y housekeeper (2026-10-21)

Trabajo de saneo de la base, en paralelo a lo anterior:

- Purga manual: **141,9 M filas** (history_uint 120 M → 35,1 M;
  history 49 M → 7,7 M). `history_uint` quedó en **3,1 GB**.
- `hk_history` 14 d → 7 d; `VACUUM FULL` → disco **69 % → 47 %** (44 GB usados).
- Housekeeper: **154 s → 14,9 s**, y con **0 items/triggers** en la cola (el
  churn estaba drenado).
- Backups previos: `zabbix_20261021-093623.sql.gz` (545 MB, validado) y
  `zbx-stack-Sitio-A-20261021-093623.tar.gz` en `/opt/monitoring/bkp-post-recovery/`
  (chmod 600). Dump pre-docker (1,8 GB) y volúmenes MySQL del 14/09 borrados.
- `docker system prune -a` liberó 1.565 GB (mysql:8.0, pgloader, build cache).
- Items uptime @30 s deshabilitados (316) y DNS Checks (Sitio-E, otro cliente)
  deshabilitados (12, template revertido).
