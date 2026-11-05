# LLD de VLANs por trapper — SOLO Sitio-A

> **Alcance: SOLO los CHR de Sitio-A** (SW-ejemplo-501/502/601/602/701/702/703).
> Esta solución existe porque los CHR de Sitio-A **terminan el servicio PPPoE
> "Enlace" de ~2.000 usuarios**, y por eso su `ifTable` se infla a **2.190
> filas**: un walk de una sola columna son **118.784 bytes** y el valor de un
> item Zabbix se corta a **65.535 bytes**. En los demás sitios (Sitio-B y otros
> clientes) la LLD por SNMP walk funciona sin cambios: **no portar este
> diseño sin volver a medir la `ifTable`**.

## Qué cambió y por qué

La regla LLD `net.vlan.discovery` usaba como master el item SNMP
`net.vlan.walk` (4 columnas de la `ifTable`). Con la `ifTable` inflada, el
valor del master llegaba **truncado**, el motor LLD parseaba un subconjunto
**arbitrario** (el `SNMP_WALK_TO_JSON` reordena por hash) y se descubrían
**2 de las 8 VLANs** (en 703, en un momento, ninguna).

Ahora el master es un **item trapper** alimentado por un script que publica un
JSON chico y exacto con las VLANs.

### Carga SNMP: antes y después

Unidades: **varbinds por minuto, por CHR**. Lo que se mide contra el router
real (desde el host de Sitio-A, 2026-10-21) y lo que se calcula a partir de las
filas verificadas está marcado.

| Magnitud | Antes (item SNMP `net.vlan.walk`) | Ahora (mapper, 1 columna) | Origen |
|---|---|---|---|
| Columnas walkeadas | 4 (`dot1q nombre/alias`, `ifDescr`, `ifType`) | 1 (`ifDescr`) | — |
| Filas de la ifTable | 2.201 | 2.201 | **medición** (walk real en 703) |
| Varbinds por ciclo | 8.805 (4 × 2.201) | 2.201 (1 × 2.201) | **cálculo** |
| Cadencia | cada 5 min | cada 30 min | configuración |
| **Varbinds/min por host** | **1,761** | **0,073** | **cálculo** (8.805/5 y 2.201/30) |
| **Varbinds/min de la flota (7 CHR)** | **12,3** | **0,51** | **cálculo** |
| Tiempo de agente SNMP por ciclo | **~195 s** (58,5 + 48,9 + 40,3 + 46,7 s, una columna cada una) | **45-90 s** (3 corridas: 49,7 / 44,3 / 88,5 s) | **medición** |
| % del tiempo del agente SNMP | ~65 % (195 s de cada 300 s) | ~2,8 % (50 s de cada 1.800 s) | **cálculo** |
| Bytes que llegan al master | 128.771 (4 columnas) | 331 (8 VLANs en JSON) | **medición** |

**Reducción: −95,8 % de varbinds/min** y **−90 % de tiempo de agente SNMP** del
CHR más cargado. El número que más duele es el del **tiempo de agente**: el
walk viejo tardaba ~195 s y **excedía el timeout de 60 s del item**, así que el
item fallaba ("only partial data received") y el router seguía laburando el
walk abortado. Ese era el motivo de que la LLD no tuviera nada que parsear.

> El walk nuevo también tarda ~45-90 s (no ~2 s): con ~2.000 sesiones PPPoE
> el agente del MikroTik procesa 2.195 interfaces a ~0,02-0,04 s cada una.
> Medirlo con `snmpbulkwalk -Cn25` da el mismo tiempo (47,8 s), o sea que el
> cuello de botella es el router, no el cliente.

Los items de tráfico de cada VLAN **siguen consultando el router**: 2 GETs por
VLAN por minuto (in + out). En 703 son 16 GETs/min (8 VLANs). Con la
normalización de T5 (los 10 items legacy deshabilitados) la cadena de VLANs
de 703 pasó de **26 a 16 GETs/min (−10 GETs/min, −38 %)**.

| Cadena completa de VLANs en 703 | Antes | Ahora |
|---|---|---|
| GETs/min de los items de VLAN | 26 (16 de la LLD + 10 legacy) | 16 (solo la LLD) |
| Varbinds/min del walk | 0,073 | 0,073 |
| **Total varbinds/min** | **26,1** | **16,1** |

La cifra final depende de **cuántas VLANs se descubran por host**: cada VLAN
descubierta agrega 2 GETs/min. Con las VLANs medidas hoy (601: 6, 602: 6,
701: 6, 702: 10, 703: 8 = 36 VLANs en 5 CHR) la flota consulta
**72 GETs/min** de contadores + **0,51 varbinds/min** de walk.

## Decisión en una línea

| Pieza | Antes | Ahora |
|---|---|---|
| Master de la LLD | item SNMP `net.vlan.walk` (4 columnas) | item **trapper** `net.vlan.map` (JSON, ~500 bytes) |
| Origen del dato | SNMP walk dentro del item | `scripts/vlan_mapper.py` en el host, cron |
| Macros de la LLD | autogeneradas (SNMP walk) | **declaradas** (`lld_macro_paths`) |
| Prototipos | `net.vlan.in/out[ifHC{In,Out}Octets.{#SNMPINDEX}]` | **sin cambios** |

## El contrato (verificado en el lab local, Zabbix 7.4.13)

Salida de `scripts/lab_lld_shape_test.py` (reproducible, idempotente, exit 0):

```
| JSON del master (valor del item trapper tipo 2):
    [ {"ifdescr":"vlan175","ifname":"vlan175","index":102}, ... ]

| Macro paths (lld_macro_paths de discoveryRule.create/update):
    {#IFDESCR}   -> $.ifdescr
    {#IFNAME}    -> $.ifname
    {#SNMPINDEX} -> $.index
```

**Lo que NO funciona** (probado en el lab, no en teoría):

| Variante | Resultado |
|---|---|
| `$.[0].<campo>` | no resuelve las macros → no descubre nada |
| `$.[*].<campo>` | no resuelve las macros → no descubre nada |
| JSON con objeto en vez de array | no descubre nada (sin error en el log) |
| Regla **sin** `lld_macro_paths` | **no descubre nada y no deja error en el log** |

Ese último punto es el que más fácil se lleva una sorpresa: con un master que
no es SNMP, las macros **hay que declararlas**. Sin ellas la LLD falla en
silencio.

### Calls de API exactas

```jsonc
// item.create — el master nuevo (tipo 2 = Zabbix trapper en 7.4)
{"hostid": "<host>", "key_": "net.vlan.map", "type": 2, "value_type": 4, "delay": "0"}

// discoveryRule.create — la regla apunta al master nuevo (tipo 18 = dependent)
{"hostid": "<host>", "key_": "net.vlan.discovery", "type": 18, "delay": "0",
 "master_itemid": "<itemid de net.vlan.map>",
 "lld_macro_paths": [{"lld_macro": "{#IFDESCR}", "path": "$.ifdescr"},
                     {"lld_macro": "{#IFNAME}",  "path": "$.ifname"},
                     {"lld_macro": "{#SNMPINDEX}", "path": "$.index"}]}

// itemPrototype.create — los prototipos NO cambian (salvo el interfaceid)
{"hostid": "<host>", "ruleid": "<ruleid>", "type": 20,
 "key_": "net.vlan.in[ifHCInOctets.{#SNMPINDEX}]",
 "snmp_oid": "1.3.6.1.2.1.31.1.1.1.6.{#SNMPINDEX}"}
```

Quirks de la API 7.4 que condicionan esto:

- La **numeración de tipos cambió** en 7.4: `2` = Zabbix trapper, `18` =
  dependent, `20` = SNMP agent (verificado en el lab, no de memoria).
- `discoveryRule.create` **no** acepta `item_prototypes`: los prototipos se
  crean con `itemPrototype.create` (que exige `interfaceid`).
- `discoveryRule.create` **no** acepta `macros`: las macros de LLD van en
  `lld_macro_paths`, con las claves `lld_macro` y `path` (las escribe en la
  tabla `lld_macro_path`).
- Una regla LLD dependiente exige `delay: 0`.
- `task.create` type 6 ("Execute now") **no** sirve para esta regla: el master
  es trapper y el server rechaza el pedido ("wrong master item type"). Para
  forzar un rediscover hay que **cambiar el valor del master** (publicar un
  JSON distinto).

## Cómo funciona

```
cron (host Sitio-A, cada 30 min)
  └─ scripts/vlan_mapper.py
       ├─ snmpwalk 1.3.6.1.2.1.2.2.1.2   (ifDescr, UNA columna) por CHR
       ├─ filtra las VLANs (pattern + whitelist de Sitio-A)
       └─ docker exec zabbix-server zabbix_sender -s <host> -k net.vlan.map -o '<json>'

Zabbix (template 10869; 10868 NO tiene hosts enlazados)
  ├─ item  net.vlan.map         (tipo 2 = Zabbix trapper en la API 7.4)
  └─ regla net.vlan.discovery   (tipo 18, delay 0, master = net.vlan.map)
       macros explicitas: {#IFDESCR}, {#IFNAME}, {#SNMPINDEX}
       prototipos 131405/131406: SIN CAMBIOS
```

El container `zabbix-server` de Sitio-A **no tiene `snmpwalk`** (sí `python3` y
`zabbix_sender`); el **host** sí. Por eso el mapper corre en el host y publica
con `docker exec`. No hace falta tocar el container, ni bind mounts, ni
instalar nada.

## Estado del rollout (hecho el 2026-10-21)

El rollout fue a **los 7 CHR**, no solo a 703: el cambio es en el template 10869
(el maestro) y el cron publica a toda la flota. Lo que se verificó en
profundidad es **703** (el piloto); en los otros 6 se verificó que la LLD no
quedó con errores y que el número de items no cambió.

| Qué | Dónde | Antes | Ahora |
|---|---|---|---|
| Master de la LLD | template 10869, item **131403** `net.vlan.walk` | SNMP, 4 columnas, 5 min | **deshabilitado** (queda en el repo para el rollback) |
| Master nuevo | template 10869, item **134510** `net.vlan.map` | — | trapper (tipo 2), delay 0, `trapper_hosts=127.0.0.1` |
| Regla LLD | template 10869, item **131404** | master = 131403, `SNMP_WALK_TO_JSON` | master = 134510, `lld_macro_paths` explícitas, sin `SNMP_WALK_TO_JSON` |
| Prototipos | 131405 / 131406 | — | **sin cambios** |
| Whitelist de 703 | macro de host `{$Sitio-A.VLAN.MATCHES}` | `^(vlan250\|vlan301\|vlan305)$` | `^(vlan250\|vlan301\|vlan305\|vlan175\|vlan190\|vlan220\|vlan225\|vlan235)$` |
| Mapper | host Sitio-A | — | `/opt/monitoring/vlan_mapper.py` + `vlan_mapper_config.json` + cron `*/30` |

### Estado final de 703

| Objeto | itemids | Estado |
|---|---|---|
| Items de VLAN de la LLD (8 VLANs × in/out) | 134096-134101 (98/99/100) + 134518-134527 (102-106) | **habilitados**, con key y OID correctos y datos cada 60 s |
| Items legacy (renombrados) | 134499-134508 | **BORRADOS** (T5, con el pedido explícito del usuario): sin referencias, historia (~7,6 h) respaldada en `templates/backup/2026-10-21/vlan_lld_703_legacy_history.csv` |
| Agregado del dashboard "MKT 703 - VLANs" (widget 67543 → graph 8525) | 16 series, **todas a items de la LLD** | OK |
| Graphs por VLAN de la LLD | 8522/8523/8524 (250/301/305) + 8618-8622 (175-235) | OK |
| Graphs legacy | 8613-8617 | **borrados** (verificado: ningún widget los referenciaba) |
| Master trapper en 703 | 134517 | recibe el JSON de las 8 VLANs |
| Walk SNMP viejo | 133999 | deshabilitado |

Los 7 CHR quedaron con la regla LLD **sin errores** y con el trapper
instalado. 501 y 502 están caídos (sin SNMP) y en mantenimiento: el mapper los
saltea con aviso.

### La LLD NO adopta items que no son suyos (medido en el lab)

| Caso | Resultado medido |
|---|---|
| A: item manual (flags 0) con la misma key | **no lo adopta**: error `Cannot create item "...": item with the same key already exists`. No crea duplicado; el item manual sigue collectando |
| B: item descubierto por **otra** regla con la misma key | **no lo adopta**: mismo error, sin duplicado |
| C: segunda corrida de la **misma** regla | **sí lo adopta**: mismos itemids, sin duplicados, historial intacto; solo crea lo nuevo |

Por eso los 10 items que en 703 se habían migrado a mano (5 VLANs × in/out) se
**renombraron** a `net.vlan.in.legacy[ifHCInOctets.<idx>]` /
`net.vlan.out.legacy[ifHCInOctets.<idx>]` (mismo itemid, misma historia) para
liberar las keys canónicas, y en T5 se **deshabilitaron** (no se borraron) una
vez que el agregado 8525 se re-apuntó a los items de la LLD.

### La whitelist real es la macro **por host**, no la del template

El template 10869 define `{$Sitio-A.VLAN.MATCHES}` con la unión de todas las VLANs
de Sitio-A, pero **cada CHR la sobreescribe a nivel host** con su propia lista.
El filtro de la LLD usa la del host, así que ésa es la whitelist efectiva, y
**la macro de host es la única autoridad** de qué se monitorea en un CHR.

#### Coherencia de macros (2026-10-21)

El par de macros era incoherente: `MATCHES` la sobreescribía cada host y
`NOT_MATCHES` la heredaba del template. Y el valor del template para `MATCHES`
(unión de 36 VLANs) **no lo usaba ningún host**: era un default engañoso —un
CHR recién linkeado heredaría la unión y descubriría VLANs que no son suyas.

| Macro | Dónde | Valor | Para qué |
|---|---|---|---|
| `{$Sitio-A.VLAN.MATCHES}` | **template 10869** | `^$` | Default **fail-safe**: un host sin lista propia no descubre ninguna VLAN (igual que 501 hoy). |
| `{$Sitio-A.VLAN.MATCHES}` | **cada CHR (7)** | su lista | La whitelist real del CHR (el filtro de la LLD). |
| `{$Sitio-A.VLAN.NOT_MATCHES}` | template 10869 | `^pppoe-.*` | Se hereda: descarta el churn PPPoE. |
| `{$Sitio-A.VLAN.UNIVERSE}` | template 10869 | unión de 36 VLANs | **DOCUMENTAL**: qué VLANs son de Sitio-A. **No la usa ninguna automatización** (ni el filtro ni el mapper). |

> Ojo con el mapeo: en la base de Sitio-A **10848 = SW-ejemplo-601 = 10.0.0.10** y
> **10846 = SW-ejemplo-602 = 10.0.0.11**. Algunas notas del repo tienen 601/602
> cruzados.

#### El mapper NO lleva listas de VLANs

El mapper publicaba la unión de VLANs y, desde la ola 3, también una lista por
host (`hosts[].vlans`): **dos fuentes de verdad** para lo mismo. Si un técnico
agregaba una VLAN a la macro del host, el mapper no la publicaba y la LLD
nunca la veía.

Ahora el mapper **no filtra por ninguna lista**: publica **todas** las
interfaces `vlan*` que encuentra en el router y loguea cuáles publica. La
macro de host decide (el filtro de la LLD rechaza lo que no está en ella, así
que publicar de más es inofensivo). Agregar una VLAN a un CHR es **tocar una
sola lista**: su macro.

| CHR | hostid | IP | macro de host `{$Sitio-A.VLAN.MATCHES}` | VLANs en el router | Mapper publica | La LLD descubre |
|---|---|---|---|---|---|---|
| 501 | 10844 | 10.0.0.7 | `^$` | — (caído) | — | — |
| 502 | 10845 | 10.0.0.9 | 175/190/220/225/235 | — (caído) | — | — |
| 601 | 10848 | 10.0.0.10 | 125/130/135/150/165/170 | 9 | 9 | 6 (las de su macro) |
| 602 | 10846 | 10.0.0.11 | 111/115/185/205/210/230 | 9 | 9 | 6 |
| 701 | 10877 | 10.0.0.12 | 100/120/160/180/240/245 | 7 | 7 | 6 |
| 702 | 10878 | 10.0.0.13 | 105/110/140/145/155/195/215/310/315/320 | 14 | 14 | 10 |
| 703 | 10879 | 10.0.0.14 | 250/301/305/175/190/220/225/235 | 10 | 10 | 8 |
| 401 | 10886 | 10.0.0.6 | 105/160/220/225/230/235/250/301/305/320 | 11 (vlan10 down) | 11 | 10 |
| 402 | 10887 | 10.0.0.8 | `^$` | 2 (vlan10 y vlan499, down) | 2 | 0 |

Las VLANs que el router tiene y el host no monitorea están **operativamente
down** (`ifOperStatus=2`, medido por SNMP): son restos de migraciones (vlan190
vivía en 502 y se movió a 703). Monitorearlas dejaría series muertas en el
dashboard y dispararía el trigger de "sin tráfico" sin motivo.

**Medición del criterio de aceptación**: después del cambio, la corrida del
cron + rediscover **no cambió el conjunto de items descubiertos en ningún CHR**
(mismo itemid, misma key, mismo OID: 72 items, idénticos antes y después) y
ninguna regla LLD quedó con error.

### Qué publica el mapper (dry-run desde el host de Sitio-A, 2026-10-21)

Publica **todas** las interfaces `vlan*` del router (las que la macro del
host no acepta, las rechaza el filtro de la LLD):

| CHR | filas de ifTable | VLANs publicadas por el mapper |
|---|---|---|
| 501 | — | (sin SNMP: se saltea con error) |
| 502 | — | (sin SNMP: se saltea con error) |
| 601 | 1.408 | 9 |
| 602 | 1.355 | 9 |
| 701 | 1.638 | 7 |
| 702 | 2.364 | 14 |
| 703 | 2.091 | 10 |

## Puesta en marcha (reproducible)

```bash
# 1. mapper en el host de Sitio-A
scp -P 14022 scripts/vlan_mapper.py zabbix@<host>:/opt/monitoring/vlan_mapper.py
python3 -c "import json, vlan_mapper; json.dump(vlan_mapper.DEFAULT_CONFIG, open('/opt/monitoring/vlan_mapper_config.json','w'), indent=2)"

# 2. dry-run: imprime el JSON por CHR y no publica nada
cd /opt/monitoring && python3 vlan_mapper.py --config vlan_mapper_config.json --dry-run --verbose

# 3. una corrida real para un CHR (pilot)
python3 vlan_mapper.py --config vlan_mapper_config.json --host SW-ejemplo-703

# 4. cron cada 30 min (usuario zabbix)
*/30 * * * * /usr/bin/python3 /opt/monitoring/vlan_mapper.py --config /opt/monitoring/vlan_mapper_config.json >> /opt/monitoring/vlan_mapper.log 2>&1
```

Para **desinstalar**: borrar la línea del crontab (`crontab -e`) y, si se
quiere, `rm /opt/monitoring/vlan_mapper.py /opt/monitoring/vlan_mapper_config.json`.

## Rollback — ENSAYADO en el lab (2026-10-21)

> El ensayo es **en el lab local**, no en Sitio-A. Script reproducible:
> `python3 scripts/lab_lld_rollback_test.py` (exit 0, 14 verificaciones,
> idempotente: se puede correr dos veces seguidas y el lab queda como estaba —
> borra al final todo lo que creó). Tarda ~2,5 min.

| # | Paso | Llamada | Qué se verifica | Tiempo |
|---|---|---|---|---|
| 1 | Quitar las `lld_macro_paths` de la regla | `discoveryRule.update {"itemid": <regla>, "lld_macro_paths": []}` | la tabla `lld_macro_path` queda con 0 filas para esa regla y la LLD **no descubre items nuevos** (sin macros no resuelve `{#SNMPINDEX}`) | 0,1 s |
| 2 | Re-apuntar el master al item SNMP walk | `discoveryRule.update {"itemid": <regla>, "master_itemid": <net.vlan.walk>}` | `master_itemid` de la regla == el itemid del walk | 0,1 s |
| 3 | Trapper deshabilitado y SNMP walk habilitado | `item.update {"itemid": <trapper>, "status": 1}` + `item.update {"itemid": <walk>, "status": 0}` | el trapper queda deshabilitado y el walk habilitado | 0,1 s |
| 4 | Dejar de publicar el JSON (equivale a sacar el cron) | `crontab -e` → borrar la línea del mapper | el trapper **rechaza** el JSON (`processed: 0; failed: 1`) y su valor no cambia | 15 s |

Verificaciones finales del ensayo: el master SNMP walk no tiene valor (la LLD
no puede parsear nada), **no se descubrió ningún item nuevo** tras el
rollback, el trapper quedó deshabilitado y **no quedaron items descubiertos
huérfanos**.

> Nota: el campo `error` de la regla **conserva el último mensaje** (no se
> limpia solo). En producción se limpia en el próximo rediscover exitoso.

Volver al master SNMP en Sitio-A son las mismas 4 llamadas (por API, contra el
template 10869):

```jsonc
// 1) item.update: rehabilitar el walk SNMP (131403) -> status 0
{"itemid": "131403", "status": 0}

// 2) item.update: desactivar el trapper (134510) -> status 1
{"itemid": "134510", "status": 1}

// 3) discoveryRule.update: volver al master SNMP y sacar las macro paths
{"itemid": "131404", "master_itemid": "131403", "lld_macro_paths": [],
 "preprocessing": [{"type": 29, "params": "{#IFDESCR}\n1.3.6.1.2.1.2.2.1.2\n0\n{#IFNAME}\n1.3.6.1.2.1.31.1.1.1.1\n0\n{#IFALIAS}\n1.3.6.1.2.1.31.1.1.1.18\n0\n{#IFTYPE}\n1.3.6.1.2.1.2.2.1.3\n0", "error_handler": 0},
                   {"type": 20, "params": "1h", "error_handler": 0}]}

// 4) el cron del mapper: sacarlo (crontab -e) -> deja de publicar
```

Los items ya descubiertos (`net.vlan.in/out[ifHC{In,Out}Octets.<idx>]`) **no se
borran**: la LLD los adopta por key cuando vuelve a descubrir las mismas
VLANs (medido, caso C). Si hubiera que purgar la discoveries, primero
re-apuntar los graphs (los graphs apuntan a itemids concretos).

Los 10 items legacy de 703 (134499-134508) siguen **deshabilitados** con su
historia: para volver a usarlos hay que `item.update {"itemid": ..., "status": 0}`
y re-apuntar el agregado 8525 a ellos (el `gitems` del graph se puede leer de
la tabla `graphs_items`; la API 7.4 no expone los items de un graph en
`graph.get`).

## Items y reglas involucrados

| Objeto | Dónde | itemid |
|---|---|---|
| `net.vlan.walk` (master SNMP viejo, **deshabilitado**) | template 10869 | 131403 (copia en 703: 133999) |
| `net.vlan.discovery` (regla LLD) | template 10869 | 131404 (copia en 703: 134008) |
| `net.vlan.in[ifHCInOctets.{#SNMPINDEX}]` | prototipo | 131405 (copia en 703: 134032) |
| `net.vlan.out[ifHCOutOctets.{#SNMPINDEX}]` | prototipo | 131406 (copia en 703: 134033) |
| `net.vlan.map` (master trapper nuevo) | template 10869 | **134510** (copia en 703: 134517) |
| Items de VLAN en 703 | host 10879 | 134096-134101 (ya LLD) + 134518-134527 (nuevos) |
| Items legacy en 703 | host 10879 | 134499-134508 (renombrados y **deshabilitados**, historia intacta) |
| Graphs por VLAN (LLD) | host 10879 | 8522/8523/8524 + 8618-8622 |
| Graphs legacy | host 10879 | 8613-8617 (**borrados** el 2026-10-21) |
| Agregado del dashboard | host 10879 | 8525 ("MKT 703 - All VLANs Traffic", widget 67543) |

Backups del cambio: `templates/backup/2026-10-21/` (export del template antes
y después + dump SQL de las filas de 703, del template y de los objetos de T5).

## Verificación

```bash
python3 scripts/test_vlan_mapper.py      # exit 0 — parser, filtro, payload, idempotencia
python3 scripts/lab_lld_shape_test.py     # exit 0 — contrato LLD verificado en el lab
```

El test del mapper corre **sin red** contra la fixture sintética
`scripts/fixtures/vlan_mapper/chr_703_ifdescr_walk.txt` (2.190 filas que
replican la `ifTable` de un CHR de Sitio-A: 8 VLANs con los ifIndex verificados +
2.159 interfaces dinámicas PPPoE), en el formato real que devuelve
`snmpwalk -Oq` en Sitio-A (raíz `iso.`).

El lab queda con un host de prueba, `vlan-lld-shape-lab` (hostid 10663, grupo
"Lab LLD Shape"), con sus items, reglas y prototipos. Para borrarlo:

```bash
# API del lab (user.login Admin/zabbix)
host.delete {"hostids": ["10663"]}
```

El respondedor SNMP mínimo que usa el test **se baja solo** al terminar
(`docker exec zabbix-server pkill -f VLAB_LLD_MINI_SNMP` es el respaldo manual).



## Coherencia de macros (OLA 5b, 2026-10-21)

| Macro | Dónde | Valor | Para qué |
|---|---|---|---|
| `{$Sitio-A.VLAN.MATCHES}` | **template 10869** | `^$` | Default **fail-safe**: un CHR recién linkeado no descubre VLANs hasta que alguien le setee su lista (igual que 501). |
| `{$Sitio-A.VLAN.MATCHES}` | **cada CHR (7)** | su lista | La whitelist real (6/6/6/6/10/8 VLANs + 0 en 501). |
| `{$Sitio-A.VLAN.NOT_MATCHES}` | template 10869 (heredada) | `^pppoe-.*` | Descarta el churn PPPoE. |
| `{$Sitio-A.VLAN.UNIVERSE}` | template 10869 | unión de 36 VLANs | **DOCUMENTAL**: qué VLANs son de Sitio-A. No la usa ni el filtro ni el mapper. |

Antes el template traía la unión de 36 en `MATCHES` y **ningún host la usaba**:
era un default engañoso (un CHR nuevo habría heredado la unión y descubierto
VLANs ajenas). La unión quedó como `UNIVERSE`, que es lo que es: documentación.

**El nombre de la regla**: el template 10869 y sus 7 copias en los CHR se llaman
`Interface VLAN discovery` (lo pidió el usuario; antes el template decía
`Sitio-A VLAN interfaces discovery` y las copias ya decían `Interface VLAN
discovery`).

## Lado PPP: conteo de sesiones y LLD de dedicados (OLA 5a)

> **Aplicado en Sitio-A el 2026-10-22 (OLA 5b).** El relevamiento de abajo es el
> estado **antes** del cambio; el estado final está en "Estado final en Sitio-A
> tras la OLA 5b". El diseño se validó en el lab y se aplicó por API.

### Antes de 5b: relevamiento read-only (2026-10-22)

| Objeto | Dónde | itemid | Tipo | Detalle |
|---|---|---|---|---|
| `net.ppp.walk` (master SNMP) | template **10870** "PPP Dedicated Users by SNMP" | 131645 | 20 | `walk[1.3.6.1.4.1.14988.1.1.2.1.1.2]`, delay 5m, history 3d |
| `net.ppp.discovery` (regla LLD) | template 10870 | 131649 | 18 | master 131645, delay 0, **1 filtro**: `{#PPP_NAME}` matches `{$PPP.DEDICATED.MATCHES}` |
| `net.ppp.in[{#PPP_NAME}]` | prototipo, template 10870 | 131653 | 20 | OID `1.3.6.1.4.1.14988.1.1.2.1.1.8.{#SNMPINDEX}` |
| `net.ppp.out[{#PPP_NAME}]` | prototipo, template 10870 | 131654 | 20 | OID `1.3.6.1.4.1.14988.1.1.2.1.1.9.{#SNMPINDEX}` |
| `mikrotik.ppp.active.raw` | **local de cada CHR** (no hay template dueño) | 130281/130282/130283/130284/133656/133658/**134040** | 20 | `walk[1.3.6.1.4.1.14988.1.1.2.1.1.2]`, history 2-3 d |
| `mikrotik.ppp.active.count` | **local de cada CHR** (renombrado a `.legacy` en el intento previo) | **134530-134536** | 18 | master = el `raw` de su host, delay 0, value_type float, preprocessing **JavaScript** que cuenta las líneas `<pppoe-` |

Puntos clave:

- **La regla de PPP dedicados NO tiene filas en `lld_macro_path`**: su master
  es un SNMP walk, así que Zabbix **autogenera** las macros desde los nombres
  MIB (lo mismo que pasaba con la LLD de VLANs antes de migrarla).
- El preprocessing de la regla es `SNMP_WALK_TO_JSON` con el par
  `({#PPP_NAME}, 1.3.6.1.4.1.14988.1.1.2.1.1.2, 0)` + `DISCARD_UNCHANGED_HEARTBEAT 1h`.
- **703 NO tiene la LLD de dedicados** (el template 10870 no está linkeado a
  703): la regla existe en 501, 502, 601, 602, 701 y 702.
- La macro `{$PPP.DEDICATED.MATCHES}` vive **solo en el template 10870**
  (ningún host la sobreescribe):
  `(?i)^(<pppoe-suscriptor-1607>|<pppoe-suscriptor-3154>|<pppoe-suscriptor-1610>|<pppoe-suscriptor-0772>|<pppoe-suscriptor-1791>|<pppoe-suscriptor-1427>|<pppoe-suscriptor-4955>|<pppoe-suscriptor-3334>|Enlace-patrullarural)$`

### El conteo actual: ¿es correcto? (medido)

Medición por SNMP read-only desde el host de Sitio-A (2026-10-22, 2 lecturas de 703
separadas 2 min):

| CHR | filas de la tabla de sesiones PPP | interfaces `<pppoe-` en la ifTable | conteo que guarda Zabbix hoy | Δ |
|---|---|---|---|---|
| 601 | 1.387 | 1.387 | 1.388 | +1 |
| 602 | 1.342 | 1.341 | 1.340 | −1 |
| 701 | 1.626 | 1.627 | 1.627 | +1 |
| 702 | 2.348 | 2.348 | 2.347 | −1 |
| 703 | 2.078 | 2.079 | 2.078 | 0 |
| 703 (2ª lectura, +2 min) | 2.078 | 2.078 | — | — |

**Veredicto: los dos números son lo mismo** (cada sesión PPP tiene su interfaz
`<pppoe-` en la `ifTable`; la diferencia de ±1-2 es el timing entre el walk y
la lectura de Zabbix). Y el **conteo que guarda Zabbix hoy ya es exacto**:
el JavaScript cuenta las líneas `<pppoe-` del **valor en caché** (que sí
trae el walk completo), no del valor guardado.

Lo que **sí** está roto es el **historial del item raw**: el valor se guarda
**truncado a 65.535 bytes** (la mitad de los ~134 KB del walk de 703), y
además el truncamiento corta **a mitad de una línea**. O sea: el número es
correcto, pero **no se puede auditar** (el `raw` no sirve para reconstruir las
sesiones).

Por eso el diseño del mapper no arregla el número (ya era correcto) sino
**la fuente**: el conteo pasa a ser un valor publicado por el mapper (walk
completo, sin pasar por el historial truncado) y el mapa de dedicados se
publica aparte.

### Diseño del mapper extendido

| Qué | Key | Contenido | Tamaño |
|---|---|---|---|
| Mapa de VLANs (ya existe) | `net.vlan.map` | `[{"ifdescr","ifname","index"}]` por VLAN | ~500 B |
| **Conteo de sesiones PPP** | `mikrotik.ppp.active.count` (la key existente) | el número, como texto (`"2078"`) | 4 B |
| **Mapa de PPP dedicados** | `net.ppp.map` (key nueva) | `[{"ppp_name":"<pppoe-suscriptor-1791>","index":24014}]` | **52-242 B** (¡nunca el mapa completo!) |

- El **conteo** se publica bajo la key que **ya usa el item existente**:
  en la OLA 5b ese item **pasó** de *dependent* (tipo 18) a *trapper* (tipo 2)
  y perdió el paso JavaScript (el valor llega ya calculado). La key y el
  **nombre** ("PPP active users") no cambiaron → los widgets del dashboard
  que lo referencian **por nombre** siguen funcionando sin tocar el dashboard.
- El **mapa de dedicados** va a una key nueva (`net.ppp.map`), que es el
  master de la LLD de dedicados desde la OLA 5b. El JSON tiene que ser
  **chico**: con 2.079 sesiones, publicar el mapa completo serían ~100 KB (no
  entra en los 64 KB del item) → por eso solo van las dedicadas (1-5 por CHR).
- El **`{#SNMPINDEX}`** de los prototipos es el **índice de fila de la tabla
  PPP** (el sufijo del OID), que **no es correlativo**: en los datos reales va
  de 1.241 a 4.644 (703) y hasta 206.193 (602). El mapper lo publica tal
  cual, leído del OID.
- **De dónde sale la whitelist**: de la **macro del template** (fuente única),
  leída **por psql read-only** desde el host de Sitio-A
  (`docker exec zabbix-postgres psql -U zabbix -d zabbix -At -c "select value
  from hostmacro where hostid=10870 and macro='{$PPP.DEDICATED.MATCHES}'"`).
- **Normalización del nombre**: la sesión de patrullarural se loguea como
  `Enlace-patrullarural`, mientras el resto usa `<pppoe-...>`. El mapper
  publica esa entrada como `<pppoe-suscriptor-3334>` (mapa de equivalencias en
  `filter_dedicated`), así la LLD y los widgets usan un nombre consistente.
  El parche nació directo en el host y se sincronizó al repo el 2026-11-02.
  **El usuario `zabbix` está en el grupo `docker`**, así que el psql no
  necesita contraseña → es viable. Si el psql no estuviera disponible, el
  mapper cae al `whitelist_fallback` de la config y, si tampoco hay, publica
  **solo el conteo** (y avisa por log).

### Verificación con los walks REALES de Sitio-A (2026-10-22)

Corridos los filtros del mapper sobre los walks reales (bajados al lab, sin
escribir en Sitio-A):

| CHR | sesiones | dedicadas detectadas | JSON del mapa |
|---|---|---|---|
| 601 | 1.387 | 5 (arrebeef, multijactosa, garfin, franciscosellart, coopvinia) | 242 B |
| 602 | 1.342 | 1 (Enlace-patrullarural, índice 206.193) | 52 B |
| 701 | 1.626 | 1 (buratovichhnos, índice 5.083) | 52 B |
| 702 | 2.348 | 0 | 2 B |
| 703 | 2.078 | 1 (southernseeds, índice 2.520) | 51 B |

### Estado final en Sitio-A tras la OLA 5b (2026-10-22)

**Template 10870 y copias**

| Objeto | itemid | Estado final |
|---|---|---|
| `mikrotik.ppp.active.count` | **134538** (copias 134539-134545) | trapper (type 2), value_type 0, delay 0, history 31d, trends 365d, `trapper_hosts=127.0.0.1`, name **`PPP active users`** (sin cambios) |
| `net.ppp.map` | **134546** (copias 134547-134553) | trapper (type 2), value_type 4, history 1h, trends 0 |
| `net.ppp.walk` | 131645 | **deshabilitado** (status=1), conservado para rollback |
| `net.ppp.discovery` | 131649 | master **134546**, `lld_macro_paths` `{#PPP_NAME}->$.ppp_name` y `{#SNMPINDEX}->$.index`, preprocessing solo `DISCARD_UNCHANGED_HEARTBEAT 1h` (sin `SNMP_WALK_TO_JSON`) |
| Items locales raw+count | 130281-130284, 133656, 133658, 134040 / 134530-134536 | **borrados** (14 items) después de verificar 0 referencias externas |

La historia se movió **antes** de borrar los locales: **24.198 filas de
`history` + 4.269 de `trends`**. Después de la corrida del mapper hay 24.206 /
4.269 (los 8 valores nuevos de 601/602/701/702). Por host (hist/trends):

| CHR | history | trends |
|---|---|---|
| 501 | 3.249 | 859 |
| 502 | 2.743 | 837 |
| 601 | 4.194 | 873 |
| 602 | 4.194 | 905 |
| 701 | 4.194 | 337 |
| 702 | 4.190 | 337 |
| 703 | 1.442 | 121 |

**Mapper desplegado y corridas reales**

- `/opt/monitoring/vlan_mapper.py` con la config que incluye
  `ppp.session_oid=1.3.6.1.4.1.14988.1.1.2.1.1.2` y `snmp.timeout=60`;
  backup de la config en `/opt/monitoring/vlan_mapper_config.json.bak.20261022`.
- Cron `*/30`; la corrida de cierre (22:31-22:38) tardó **590,47 s**.
- **703, corrida de las 22:38 — walk PARCIAL, no rama PPP ausente**: el agente
  respondió lento y el walk se cortó antes de tiempo. El log de esa corrida
  muestra **1.449 filas de ifTable** (cuando son ~2.190) y **0 sesiones PPP**.
  El `snmpwalk` del OID de sesiones PPP sobre 703 **responde normal** (2.177
  interfaces `<pppoe-`, tabla PPP presente): lo que faltó fue el walk completo,
  no la rama PPP.
- **El guard hizo lo correcto**: con 0 filas PPP el mapper **no publica** el
  conteo (evita pisar el último valor bueno con un 0 falso) y se **auto-corrige
  en la corrida siguiente**.
- **703, corrida manual de las 23:04 — walk completo**: **2.186 filas de
  ifTable**, **10 VLANs**, **2.183 sesiones PPP**, **1 dedicada**
  (`<pppoe-suscriptor-4955>`@2520) y **las 3 publicaciones OK**. El item del
  conteo de 703 (**134545**) tomó ese valor: **2.183 a las 23:04**, ya no está
  pando.
- Valores frescos por host a las 23:04: 601 (**10848**) **1.435**, 602
  (**10846**) **1.391**, 701 (**10877**) **1.705**, 702 (**10878**) **2.451**,
  703 (**10879**) **2.183**. 501/502 no respondieron: sus items de conteo
  están en **0 desde el 20/10**.

**Items de conteo (estado final)**

7 items `mikrotik.ppp.active.count` **type 2 (trapper)**, `value_type=0`,
`status=0`, nombre **`PPP active users`**; el del template 10870 es **134538**.
Los `mikrotik.ppp.active.raw` locales quedaron en **0** (borrados ✓).

**LLD de dedicados**

El conjunto descubierto **no cambió**: **32 items**, mismos itemids y keys que
antes de la migración (501 2, 502 2, 601 10, 602 2, 701 2, 702 2, 703 0). 701
publicó mapa vacío porque `buratovichhnos` no apareció en el walk de las 22:33;
el item quedó marcado como perdido (`ts_delete`), sin crear ni borrar itemids.
En el template 10870 la regla **131649** tiene master **134546** ✓, el count
**134538** y el map **134546** son trapper ✓, y el walk **131645** está
**deshabilitado (status=1)** para rollback ✓.

**703 y la LLD de dedicados: hueco preexistente**

El vínculo de 703 al template 10870 es **parcial**: heredó solo el count y el
map, **sin la regla ni los prototipos**. Por eso su sesión dedicada
(`southernseeds`@2520) **no está monitoreada**. No es un cambio de esta ola
(703 ya estaba así antes de la migración), pero es una limitación conocida:
para cerrarla hay que **completar el vínculo del template** (así hereda la regla
y los prototipos). Cuidado: `host.update` con `templates` **reemplaza la lista
completa** de templates del host, así que hay que mandar todos, no solo el
10870.

**Dashboard**

12 páginas / 119 widgets / **0 referencias rotas** en el dashboard 1 ("Global
view"). **No se cambió nada en el dashboard**: los widgets 67523 y 67524 ya
estaban correctos.

Fundamento — constantes del frontend 7.4 (verificadas en
`/usr/share/zabbix/include/defines.inc.php` y
`widgets/topitems/includes/CWidgetFieldColumnsList.php`):

- `aggregate_function`: `AGGREGATE_NONE=0`, `MIN=1`, `MAX=2`, `AVG=3`,
  `COUNT=4`, `SUM=5`, `FIRST=6`, `LAST=7`.
- `display`: `DISPLAY_AS_IS=1`, `DISPLAY_BAR=2`, `DISPLAY_INDICATORS=3`,
  `DISPLAY_SPARKLINE=6`.
- `history`: `HISTORY_DATA_HISTORY=1`.

| Widget | Configuración real | Semántica | Veredicto |
|---|---|---|---|
| **67524** "MAXIMO DE USUARIOS POR DIA" | `aggregate_function=2`, `display=3`, `history=1` | **MAX** del día + Indicators + historial | **correcto** |
| **67523** "USUARIOS ACTIVOS POR NODO" | sin `aggregate_function` (= `NONE` → último valor), `display=2` | último valor + Bar | **correcto** |

Los dos referencian el item por nombre (`PPP active users`), que se mantuvo. Los
widgets de tráfico del dashboard son **67510/67511** y **no fijan agregación**;
no existe un widget de tráfico "máximo a 30 días" en el dashboard.

**Carga SNMP**

El walk PPP viejo corría cada **3 min** (703 cada 5 min); el nuevo corre cada
**30 min**. La frecuencia baja ~10x y el conteo/mapa ya no son items SNMP: son
trapper. Duración medida de la corrida de cierre (ifDescr + PPP, por CHR):

| CHR | Duración | % del ciclo de 30 min | PPP |
|---|---|---|---|
| 501 | 120 s (timeout) | 6,7 % | sin respuesta |
| 502 | 120 s (timeout) | 6,7 % | sin respuesta |
| 601 | 6 s | 0,33 % | 1.436 |
| 602 | 5 s | 0,28 % | 1.392 |
| 701 | 8 s | 0,44 % | 1.706 |
| 702 | 15 s | 0,83 % | 2.451 |
| 703 | 316 s | 17,6 % | walk parcial (el guard no publica; 23:04 = 2.183) |

En 703 los 316 s de la corrida de las 22:38 son de un walk **parcial y lento**
del ifDescr (el agente no llegó a completar la tabla); el guard dejó el conteo
sin publicar. No fue una rama ausente: a las **23:04** el mismo walk completó
**2.186 filas de ifTable** y publicó **2.183 sesiones**. El `%` de tiempo de
agente del PPP queda por debajo del 1 % en los CHR sanos (cálculo con
duraciones medidas, no una medición de CPU del router).

**Rollback**

Rollback mínimo de la LLD (por API, sobre el template 10870):

1. `item.update {"itemid":"131645","status":0}` (rehabilitar el walk).
2. `discoveryRule.update {"itemid":"131649","master_itemid":"131645",
   "lld_macro_paths":[],"preprocessing":[{"type":29,...},{"type":20,...}]}`
   (volver al master SNMP y al `SNMP_WALK_TO_JSON`).
3. `item.update {"itemid":"134546","status":1}` (desactivar el map trapper).

El count trapper **puede quedarse** (es mejor que el dependent+JavaScript y no
depende del walk). Para un rollback completo al mecanismo viejo hay que
restaurar los 14 items locales y su historia desde
`templates/backup/2026-10-22/ola5b_ppp_rows_antes_2225.sql` +
`ppp_active_count_history_antes_2225.csv` +
`ppp_active_count_trends_antes_2225.csv`, y borrar/deshabilitar los items
nuevos. Ese rollback completo no se ensayó en Sitio-A.

## Alta de SW-ejemplo-704 y migracion de VLANs (2026-10-26)

**Que cambio**
- Host `SW-ejemplo-704` (hostid 10884, 10.0.0.15), mismo patron que 703: templates
  10841, 10869 y 10870 (PPP vinculado completo, a diferencia de 703), grupo
  Switches, tag `administration=nodo7`. La community se copio de 703 (no se
  documenta el valor).
- Macros de 704: `{$Sitio-A.VLAN.MATCHES}` = `^(vlan120|vlan140|vlan145|vlan175|vlan190)$`
  y `{$NET.IF.IFDESCR.MATCHES}` = `^(PUBLICA|USUARIOS|NAS)$`.
- Mapper: 704 agregado a `hosts` en `/opt/monitoring/vlan_mapper_config.json`
  (backup `.bak.20261026`). Corrida real con `--host SW-ejemplo-704`: mapa de VLANs
  (6 publicadas, `vlan499` la filtra la macro), conteo PPP 1.320 y 1 dedicado.
- Macros VLAN quitadas en los viejos: 701 sin `vlan120`; 702 sin `vlan140` y
  `vlan145`; 703 sin `vlan175` y `vlan190`.
- Deshabilitados 10 items `net.vlan.in/out` de esas VLANs en los viejos
  (701: 2, 702: 4, 703: 4). Reversible con `status=0`.

**Como se verifico la migracion**
- 704 tiene trafico en las 5 VLANs (MB en 10 min).
- 701/702/703: los contadores de esas VLANs quedaron planos (delta 0 en 10 min).
  Las interfaces siguen existiendo en los routers viejos, pero ya no cursan
  trafico. El criterio fue trafico, no presencia de datos: los items viejos
  siguen devolviendo datos (contadores planos).

**Learned**
- `net.vlan.discovery` tiene master trapper (delay 0): corre solo cuando cambia
  la lista que publica el mapper. Cambiar la macro **no** dispara la LLD, por
  eso los 10 items viejos se deshabilitaron a mano. Si el cliente vuelve a poner
  una de esas VLANs en un CHR viejo, hay que re-habilitar sus items y revisar la
  macro de ese host.
- Durante la transicion, las mismas VLANs (120/140/145/175/190) existieron a la
  vez en 701/702/703 y 704. Desde SNMP no se puede confirmar si comparten
  dominio L2; es algo a confirmar con el cliente.
- `host.update` con `macros` reemplaza la lista completa: se envia la lista
  entera, no solo el cambio.
- `docker exec -i` dentro de `bash -s` por ssh consume el stdin del script: usar
  `</dev/null` en cada llamada.

### Seguimiento 2026-10-26: sesiones dedicadas que cambiaron de CHR

- `<pppoe-suscriptor-4955>` se movio a **704** (`@997`). Sus items viejos en 502
  (caido, deshabilitados) se dejan asi. El widget `67628` ("Usuario
  <pppoe-suscriptor-4955>", pagina `17874`) pasa del graph `8449` (502) al graph
  `8643` (704, creado por la prototipo de graph de la plantilla PPP).
- `<pppoe-suscriptor-1427>` ya no existe en ningun router. En 701 aparece
  `<pppoe-suscriptor-1428>`. La lista de dedicados es **exacta**, asi que el
  mapper no la publicaba y la LLD no creaba items. Se agrego
  `<pppoe-suscriptor-1428>` a la macro `{$PPP.DEDICATED.MATCHES}` del template
  10870 (`hostmacroid` 8236, 191 -> 216 caracteres). Supuesto a confirmar: que el
  `-1` sea el mismo cliente. El widget `67627` pasa del graph `8510` (items
  viejos deshabilitados) al graph `8644` (701, items vivos).
- El titulo de los widgets "Usuario <...>" es texto fijo: sigue diciendo el
  nombre viejo aunque el graph ya apunte a la sesion nueva.
- Learned: `usermacro.get` ignora `hostmacroid` como filtro (devuelve otra
  macro); para verificar una macro conviene leer la base.

### Dashboard: CHR 704 en NODOS y VLAN POR NODO (2026-10-26)

- Graphs nuevos: `8645` "Interface PUBLICA(): Network traffic (MKT 704)" (items
  del indice 22, mismo estilo que `8627` de 703) y `8646` "MKT 704 - VLANs" (las
  5 VLANs en in/out, 10 series; el primer intento tomo el mapeo del graph de 703
  y quedo con 4, se corrigio con `graph.update`).
- Widgets nuevos: "NODO 7 - MKT 704" en NODOS (pagina `17866`, `x=0 y=34`, debajo
  de 703) y "MKT 704 - VLANs" en VLAN POR NODO (pagina `17867`, `x=0 y=40`).
- Procedimiento de `docs/dashboard-update.md`: backup (`dashboard.get` + `pg_dump`
  de `dashboard*`/`widget*` en `~/backups/dashboard-704-20261026-165746`), payload
  completo, validacion con un dashboard temporal que se borro, un solo
  `dashboard.update`, verificacion por pagina. Resultado: 12 paginas, 119 -> 121
  widgets, las demas paginas identicas.
- Learned: `dashboard.get` en 7.4 no acepta `selectWidgets`; los widgets vienen
  dentro de cada pagina con `selectPages`.
- Ajuste del graph de VLANs de 704 (`8646`): enviados (color, linea) primero y
  recibidos (gris) despues, igual que `8525` de 703 (`graph.update`).
- CPU, disco y RAM de 704 (NODOS, debajo del uplink): graph `8668` "NODO 7 - MKT
  704 CPU avg", gauges de disco (`134712`, `vfs.fs.pused[hrStorageSize.131072]`)
  y RAM (`134606`, `vm.memory.util`). Para llegar ahi hizo falta:
  - Para crear CPU y disco, se habilitaron un rato las reglas
    `hrProcessorLoad.discovery` (`134613`) y `storage.discovery` (`134620`) solo
    en 704. En la plantilla y en el resto de los CHR estan **deshabilitadas**;
    703 conserva items viejos. El 2026-10-26 se volvieron a deshabilitar en 704
    para que quede igual al resto. Los items ya creados no se borran al
    deshabilitar la regla.
  - Crear `system.cpu.avg` (item calculado, tipo 15) en 704 con la formula de 703
    apuntada a 704. No es de la plantilla; 704 tiene 18 nucleos, igual que 703.
  - Las descripciones de los gauges de 703 son texto fijo de un valor viejo
    ("31.0 MB usados de 59.5 MB"); en 704 se usa `{ITEM.LASTVALUE}`.
- Dashboard: NODOS 23 -> 26 widgets; VLAN POR NODO sin cambio de cantidad.

### CPU/disco/RAM por trapper: piloto en 704 (2026-10-27)

- Motivo: `system.cpu.walk` (2 columnas) y `vfs.fs.walk` (3 columnas) corrian
  **cada 1 min** por CHR con las discovery apagadas: carga paga sin beneficio.
  Ademas RAM/disco/CPU son items **calculados** que dependen de esos walks
  (la RAM usa `hrStorageUsed/Size.Memory`, el disco la fila `131072`), o sea
  que no podia "quedarse con SNMP GET": la opcion era mapper o nada.
- El mapper (seccion `hw`, activa por host con `"hw": true`) camina
  `hrProcessorLoad` (1 columna) y 3 columnas de `hrStorage` y publica tres
  escalares: `system.hw.cpu.avg` (media de nucleos, %), `system.hw.disk.pused`
  (fila **131072**, "system disk") y `system.hw.ram.util` (fila **65536**,
  "main memory"). Matcheo **por indice**, no por descr.
- Guards estilo PPP: walk fallido o 0 filas -> no publica esa metrica.
- En 704: items trapper nuevos `134725/134726/134727`; deshabilitados
  `system.cpu.walk` (`134592`), `vfs.fs.walk` (`134603`), los calculados
  `134715/134712/134606` y **25 dependientes** descubiertos por LLD;
  widgets re-apuntados (graph `8668` -> `134725`; gauges `68115` -> `134726`,
  `68116` -> `134727`).
- Verificado: CPU 42.9 %, disco 52.1 %, RAM 12.5 % (coherentes con los items
  viejos). La corrida del cron de las 11:34 valida el piloto end-to-end.
- **Extrapolacion al resto de los CHR (2026-10-27, aplicado)**: replicado en
  los 7 hosts restantes y verificado con la corrida real del cron de las
  12:04: 601/602/701/702/703 con las 3 metricas (+704 ya estaba); 501/502
  caidos (el guard no publica; quedan listos para cuando vuelvan).
  - Triggers: el agregado de CPU (por host) re-apuntado a
    `avg(/HOST/system.hw.cpu.avg,10m)>85`; el de memoria estaba **linkeado al
    template** (40441) -> deshabilitado en el template (apaga las 7 copias) y
    creado reemplazo host-level `High memory utilization (trapper)`; los de
    disco eran **descubiertos** por LLD (no editables) -> quedan deshabilitados
    y se crearon `Disk space is low/critically low (trapper)` host-level.
  - ~40 triggers per-core del template deshabilitados por host (ruido, quedaron
    sin item); la auditoria de deshabilitados no encontro nada ajeno al tema.
  - ~29 items por host deshabilitados (walks + calculados + dependientes);
    graphs "NODO X CPU avg" y 10 gauges del dashboard re-apuntados.
  - **Cadencia de lectura (ajuste 2026-10-27 PM)**: el dato de CPU/disco/RAM
    llega **cada 1 min** via un cron dedicado `--hw-only` (solo las tablas
    chicas de hw, sin tocar la ifTable ni la tabla PPP; log
    `vlan_mapper_hw.log`). El `--hw-only` no camina ifTable/PPP y su walk usa
    timeout propio de 10 s (un CHR caido frena 40 s, no 4 min).
  - Rollback: `/opt/monitoring/hw-rollback-20261027.json` (expresiones viejas,
    itemids, widgets).
  - API 7.4 quirks nuevos: `selectFunctions` hay que pedirlo con `"extend"`
    (con lista de campos el campo `function` viene con otra clave);
    `trigger.create` no acepta `hostid` (se deduce del item de la expresion);
    un trigger linkeado al template solo se cambia en el template; los
    triggers descubiertos no aceptan `expression` update.

## Límites conocidos

- El mapper publica **todas** las `vlan*` del router y no lleva listas: la
  autoridad es la macro de host del CHR. Una VLAN nueva hay que agregarla
  **solo** a la macro del host (el mapper la va a publicar sola).
- La macro `{$Sitio-A.VLAN.UNIVERSE}` del template es **documental**: no la usa
  ni el filtro ni el mapper (si se usara, habria que tocar dos listas).
- Si un CHR no responde, el mapper **no publica** ese host (para no vaciar su
  LLD) y sigue con los demás: hoy 501 y 502 están caídos y en mantenimiento.
- El trapper solo acepta datos de `127.0.0.1` (`trapper_hosts`): el sender
  corre dentro del container, así que la IP de origen es el loopback del
  container. Para publicar desde afuera hay que abrir `trapper_hosts`.
- La LLD solo rediscovering cuando **cambia el valor del master**: si el
  conjunto de VLANs no cambia, el cron publica el mismo JSON y no hay
  rediscover (que es lo correcto: no hay nada nuevo que descubrir).
- El walk de la ifTable tarda **45-90 s** en un CHR cargado (~2.000 sesiones
  PPPoE) y puede **cortarse antes de tiempo** si el agente está lento: la
  corrida de cierre tardó **590 s** (5 CHR vivos + 2 caídos, con 703
  degradado). El cron es cada 30 min; si un router se demora, la corrida se
  solapa con la siguiente. 703 llegó a tardar 316 s en un walk parcial del
  ifDescr.
- **Un walk PPP corto o vacío no se publica**: si el walk de sesiones PPP
  devuelve **0 filas** (walk parcial por lentitud transitoria del agente, o
  agente sin respuesta) el mapper **no publica** el conteo ni el mapa de
  dedicados. Así no pisa el último valor bueno con un 0 falso y se
  **auto-corrige en la corrida siguiente** (verificado: 703 a las 22:38 no
  publicó; a las 23:04 publicó 2.183).
- **501 y 502 están caídos**: no hay conteo ni mapa frescos; sus items de
  conteo están en **0 desde el 20/10**, el mapper los saltea con error y no
  vacía sus valores.
- *(Histórico, resuelto en Fase 2 — 2026-10-28)* El link parcial de 703 al
  template 10870 (solo count+map) quedó obsoleto: los 8 hosts están linkeados
  **solo** a "Mikrotik CHR" (10885) y las templates viejas fueron borradas.
  La whitelist de dedicados se lee del template 10885 (antes apuntaba a
  10870, que al borrarse dejaba "0 dedicadas" y vaciaba la LLD — ver
  `docs/graficos-Sitio-A.md`, mina 10).
- El export por API de Zabbix 7.4 **no incluye `lld_macro_path` ni el
  preprocessing de la regla LLD**. El YAML exportado sirve como estado de
  items/reglas; para un rollback fiel usar el dump SQL
  (`ola5b_ppp_rows_antes_2225.sql` + los CSV de historia) y las consultas de
  este documento.
- El rollback completo al mecanismo viejo (restaurar los 14 items locales y
  su historia) **no se ensayó en Sitio-A**; el rollback mínimo de la LLD sí está
  documentado arriba.
- Los 10 items legacy de 703 fueron **borrados** (T5): ya no hay items con
  OID fijo que se queden viejos si un ifIndex cambia. Su historia (~7,6 h)
  quedó respaldada en `templates/backup/2026-10-21/vlan_lld_703_legacy_history.csv`.
- El agregado 8525 muestra desde la normalización solo los items de la LLD:
  las 5 VLANs re-apuntadas (175/190/220/225/235) tienen **~2 h de historia
  visible** (la anterior, ~7,6 h, quedó en los items legacy borrados).
- El diseño **no** aplica a Sitio-B ni a los demás clientes: allí la LLD por
  SNMP walk funciona y no hay por qué cambiar nada.
- El **LLD de interfaces** (regla "Network interfaces discovery", items
  `net.if.*`) sigue keyed por `{#SNMPINDEX}`. En 703 el CHR **reasigna el ifIndex**
  al recrear las interfaces (50 -> 53 -> 66 -> 68 -> 93/96 -> 107/108): cada
  cambio deja los items viejos en "lost" (`status=1`, se borran a los 6 dias) y
  crea items nuevos. Medido el 2026-10-26: **87 altas desde el 2026-10-17** (39/18/10/20
  por dia). 601 y 602 **no** churnean (indices estables, sus graphs 7042/7080
  tienen datos frescos): el problema es propio de 703.
- Consecuencia del churn: los graphs del dashboard quedan atados a la instancia
  vieja y se ven **vacios**, aunque la metrica siga siendo correcta
  (`ifHCInOctets`/`ifHCOutOctets` son contadores HC; el graph los pasa a bps).
  No es un problema de medicion: es de identidad del item.
- **Fix aplicado el 2026-10-26**: el widget "NODO 7 - MKT 703 - 40G" (`67517`,
  pagina `17866`) apuntaba al graph `8521`, cuyas series eran los items del
  indice 96 (deshabilitados a las 06:32). Se creo el graph **`8627`**
  "Interface PUBLICA(): Network traffic (MKT 703)" con los items vivos del
  indice 107 (`134574` recibido / `134573` enviado) y se reapunto el widget. En
  7.4 **no existe** `widget.update`: se actualizo `widget_field.value_graphid`
  (fila `295600`) y se corrio `config_cache_reload`. El graph nuevo muestra
  desde las 07:02, cuando el LLD volvio a descubrir el indice actual.
- **Decision (2026-10-26): se mantiene la discovery** de interfaces en 703, sin
  fix durable (el cliente hizo cambios que recrean las interfaces). Consecuencia:
  cada vez que el CHR recree una interfaz, el graph del dashboard queda atado al
  indice viejo y hay que **reapuntar el widget** a mano (`UPDATE widget_field`
  del `graphid.0` + `config_cache_reload`) o crear el graph con los items nuevos.
  Es un limite operativo conocido, no un defecto de medicion.


## Limpieza ejemplo Fase 1 (2026-10-27)

- Dedicados legacy: `dedicados.ppp.discovery` (LLD SNMP host-level, walk de
  ifDescr cada 10 min en 501-602) y sus items `dedicado.if.*`/graphs
  (8175-8183) **eliminados**. Los enlaces dedicados quedan en el mecanismo
  mapper (`net.ppp.*`): los de 601 ya eran sesiones `<pppoe-suscriptor-0772>` etc.
  cubiertas por el whitelist; se agregaron al whitelist los tres Enlaces de
  601 por si el cliente cambia el nombre. Widget 67621 re-apuntado de 8179 a
  8180 (graph mapper de Enlace-patrullarural en 602).
- 204 items deshabilitados propios borrados (backup
  `ejemplo-cleanup-backup-20261027.json`), 24 heredados `vm.memory.*` via
  template (se borro el graph de memoria `7000` y los 3 items en 10841) y los
  20 restos del churn de ifIndex en 703.
- 5 reglas LLD sin uso (wireless/LTE/temperaturas) borradas en el template
  10841: cascada a los 8 hosts. Quedan 5 LLD por host: `net.if`, `net.ppp`,
  `net.vlan` activas + `hrProcessorLoad.discovery`/`storage.discovery`
  deshabilitadas como rollback. Los walks SNMP (`system.cpu.walk`,
  `vfs.fs.walk`, `net.vlan.walk`, `net.ppp.walk`) siguen deshabilitados como
  rollback documentado.
- Estado final: 8 hosts uniformes (48-70 items activos, 8-9 deshabilitados),
  0 triggers con funciones rotas, 0 graphs huerfanos, mapper y cron hw-only
  funcionando. Siguiente paso: plantilla unificada "Mikrotik CHR".


### Seguimiento post-limpieza (2026-10-27 PM)

- Triggers con falso positivo por diseño: "sin tráfico recibido 30m" y VLAN
  "No traffic sent" usaban `min(rate,N)=0` (un solo intervalo sin tráfico
  dispara). Corregidos a `max(rate,N)=0` (64 funciones: PPP 30m y VLAN 5m,
  prototipos incluidos). Verificado: 0 problemas activos.
- Graphs duplicados "Usuario <name>: Trafico" (manuales) eliminados; los
  oficiales son los "PPP <name>: Traffic" descubiertos por la LLD.
- Widgets 67621-67626 de USUARIOS DEDICADOS estaban sin graph (roto): se les
  asignó el graph LLD de cada sesión (nuevo `8436` para Enlace-patrullarural
  en 602, clonado de 8643).


## Plantilla "Mikrotik CHR" (2026-10-28, Fase 2)

- Nueva template **10885 "Mikrotik CHR"** que hereda las 3 viejas
  (10841/10869/10870). Los 8 hosts quedan linkeados **solo** a ella; el
  contenido se resuelve por herencia y los itemids se preservaron (adopcion
  por key): los graphs y widgets del dashboard quedaron intactos.
- Filtro de interfaces ahora vive en el TEMPLATE
  (`{$NET.IF.IFDESCR.MATCHES}` = `^(PUBLICA|USUARIOS|NAS)$`) y no por host.
- Items trapper `system.hw.*` + triggers (CPU >85% 10m, disco low/crit,
  memoria) en la template. Alta de CHR nuevo = host + template "Mikrotik CHR"
  + macro `{$Sitio-A.VLAN.MATCHES}` (+ whitelist de dedicados si aplica).
- Incidente migracion: las macros host-level del filtro desaparecieron con el
  swap -> la discovery corrio sin filtro en 601/602/701 creando ~11k items
  pppoe y saturando pollers (704 dejo de leer unos minutos). Contenido con
  filtro en template + `lifetime=0` temporal en `net.if.discovery` (la LLD
  borro los items salvajes). Verificado: 6 CHRs leyendo, 8 hosts limpios
  (netif 9-12, vlan 0-16).
- Pendiente (Fase 2b, a decidir): la template 10885 tiene duplicadas sus
  propias entidades con las heredadas (doble definicion interna: sus copias
  propias son las que quedaron vivas en los hosts). Consolidar dentro de
  10885 y retirar las 3 viejas cuando se confirme estabilidad.
- Lecciones: host.update con `templates` reemplaza (el unlink es sin clear:
  los itemids se preservan); el filtro de una LLD templada viene de macros
  del template salvo override por host — sin override y con default `.*` la
  discovery descubre TODAS las interfaces pppoe; `lifetime=0` temporal es el
  detonante de limpieza de items perdidos.


### Fase 2b: consolidacion (2026-10-28)

- **Mikrotik CHR (10885) es ahora una template independiente**: se quito la
  herencia de las 3 viejas y se borraron (10841, 10869, 10870). Backup de
  definiciones: `old-templates-backup-20261028.json` en Sitio-A.
- Verificado antes de tocar: los 8 hosts tenian sus 45 items templados
  ligados a copias propias de 10885 (cero a los padres), o sea que romper la
  herencia no borra nada de los hosts.
- Ajuste post-herencia: `system.cpu.walk` y `vfs.fs.walk` quedaron
  habilitados por el merge con los padres -> deshabilitados en la template
  (rollback igual que los demas walks).
- Estado final: 8 hosts -> solo "Mikrotik CHR"; 6 CHRs vivos leyendo
  (interfaces + hw); 248 triggers activos, 0 problemas abiertos. Alta de CHR
  nuevo = host + template "Mikrotik CHR" + `{$Sitio-A.VLAN.MATCHES}`.


### Fase 2c: discovery de interfaces al mapper (2026-10-28 PM)

- La discovery de interfaces ya NO usa el walk pesado: el mapper publica
  `net.if.map` (JSON [{index, ifdescr}]) filtrado por la macro
  `{$NET.IF.IFDESCR.MATCHES}` del host (fallback a la macro del template si
  el host no tiene la suya). La LLD trapper `net.if.discovery` descubre con
  `lld_macro_paths` ({#SNMPINDEX}, {#IFDESCR}) y los prototipos son GETs SNMP
  de 1 min (ifHCInOctets x8 = bps, ifOperStatus, ifType).
- En la template "Mikrotik CHR": item trapper `net.if.map`, regla con filtro
  IFDESCR, prototipos (in/out/status/type), graph prototype "Interface
  {#IFDESCR}(): Network traffic" y trigger prototype "Interface
  {#IFDESCR}(): Link down".
- El `net.if.walk` (el ULTIMO walk pesado) fue ELIMINADO de la template.
- Verificado: 6 CHRs con 3 interfaces descubiertas, leyendo; 4 widgets de
  uplink re-apuntados a los graphs nuevos (13068/13065/13071/13062); triggers
  de link down recreados por prototipo; Enlace-patrullarural re-habilitado.
- Causa raiz del incidente previo: el cascade de borrar las templates viejas
  deshabilito los items descubiertos atados a prototipos viejos, y el LLD
  walk-to-JSON rechazaba filas (macros IFALIAS ausentes en la template +
  formato del walk de 4 columnas). En lugar de seguir peleando ese camino se
  migro al patron mapper, que ya era el objetivo.

### Fase 2d: cierre del dashboard (2026-10-28 PM)

- "Change per second" en Zabbix 7.4 es preprocessing **type 10 con params
  vacío** (no type 2): los prototipos `net.if.in/out` lo llevan antes del
  multiplicador x8. Sin eso los gráficos mostraban el contador crudo (Tbps
  absurdos).
- Minas del cascade de templates, todas corregidas y documentadas en
  `docs/graficos-Sitio-A.md`:
  la whitelist PPP leía el template borrado 10870; borrar templates vació
  ítems/gráficos descubiertos y borró `widget_field` por FK; los gráficos
  combinados de VLANs y los de dedicados hubo que recrearlos y re-apuntar
  los widgets (13074–13078, 13089–13096).
- Estado verificado: dashboard 1 con **0** widgets graph rotos (81 widgets
  graph), 6 uplinks y 6 VLANs y 8 dedicados con sus 2 series vivas.

## Gráficos y widgets

El modelo, los patrones de cada gráfico, la receta de 6 pasos y la lista de
minas viven en **`docs/graficos-Sitio-A.md`**. Este doc cubre la recolección
(mapper, LLD, macros); ese cubre la presentación (graph → widget).
