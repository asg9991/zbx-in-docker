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
| Items legacy (renombrados) | 134499-134508 | **deshabilitados** (T5), conservan itemid e historia (456-458 filas c/u) |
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
**el mapper filtra por esa misma lista** (config `hosts[].vlans`): lo que
publica es exactamente lo que la LLD de ese CHR va a aceptar.

| CHR | hostid | IP | macro de host `{$Sitio-A.VLAN.MATCHES}` | VLANs del router | A publicar | En el router pero fuera del alcance |
|---|---|---|---|---|---|---|
| 501 | 10844 | 10.0.0.7 | `^$` | — (caído) | — | — |
| 502 | 10845 | 10.0.0.9 | 175/190/220/225/235 | — (caído) | — | — |
| 601 | 10848 | 10.0.0.10 | 125/130/135/150/165/170 | 8 | 6 | vlan190, vlan245 (**down**) |
| 602 | 10846 | 10.0.0.11 | 111/115/185/205/210/230 | 9 | 6 | vlan160, vlan235, vlan240 (**down**) |
| 701 | 10877 | 10.0.0.12 | 100/120/160/180/240/245 | 7 | 6 | vlan499 (down, no es VLAN de cliente) |
| 702 | 10878 | 10.0.0.13 | 105/110/140/145/155/195/215/310/315/320 | 14 | 10 | vlan100, vlan120, vlan160 (**down**), vlan499 (down) |
| 703 | 10879 | 10.0.0.14 | 250/301/305/175/190/220/225/235 | 9 | 8 | vlan499 (down), vlan101_alejandrovisiconte (no matchea el patrón) |

**No se amplió ninguna macro de host**: todas las VLANs que el router tiene
fuera del alcance del host están **operativamente down** (`ifOperStatus=2`,
medido por SNMP) → son restos de migraciones de VLAN (por ejemplo `vlan190`
vivía en 502 y se movió a 703). Monitorearlas dejaría series muertas en el
dashboard y dispararía el trigger de "sin tráfico" sin motivo. El mapper las
loguea como aviso para que un humano decida:

```
[2026-10-21 21:11:06] SW-ejemplo-601: en el router pero FUERA de la macro del host
(no se publican, revisar si hay que ampliar la macro): vlan10, vlan190, vlan245
```

Además el mapper tiene dos puertas: la **unión de Sitio-A** (36 IDs, la del
template: ¿es una VLAN de Sitio-A?) y la **whitelist del host** (¿la monitorea
este CHR?). En 701/702/703 existe una interfaz `vlan499` que matchea el patrón
`^vlan[0-9]+$` pero no es una VLAN de cliente: la unión la excluye.

> Ojo con el mapeo: en la base de Sitio-A **10848 = SW-ejemplo-601 = 10.0.0.10** y
> **10846 = SW-ejemplo-602 = 10.0.0.11**. Algunas notas del repo tienen 601/602
> invertidos.

### Qué publica el mapper (dry-run desde el host de Sitio-A, 2026-10-21)

| CHR | filas de ifTable | VLANs publicadas |
|---|---|---|
| 501 | — | (sin SNMP: se saltea con error) |
| 502 | — | (sin SNMP: se saltea con error) |
| 601 | 1.466 | 6 |
| 602 | 1.415 | 6 |
| 701 | 1.722 | 6 |
| 702 | 2.471 | 10 |
| 703 | 2.197 | 8 (vlan250/301/305/175/190/220/225/235) |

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

## Rollback

Volver al master SNMP son 4 llamadas (por API, contra el template 10869):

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


## Límites conocidos

- El mapper publica **solo** VLANs que pasan las dos puertas: la unión de
  Sitio-A (36 IDs, la del template) y la **whitelist del CHR** (su macro de
  host). Una VLAN nueva hay que agregarla a la unión **y** a la macro del
  host; el mapper loguea las que el router tiene y el host no.
- Si un CHR no responde, el mapper **no publica** ese host (para no vaciar su
  LLD) y sigue con los demás: hoy 501 y 502 están caídos y en mantenimiento.
- El trapper solo acepta datos de `127.0.0.1` (`trapper_hosts`): el sender
  corre dentro del container, así que la IP de origen es el loopback del
  container. Para publicar desde afuera hay que abrir `trapper_hosts`.
- La LLD solo rediscovering cuando **cambia el valor del master**: si el
  conjunto de VLANs no cambia, el cron publica el mismo JSON y no hay
  rediscover (que es lo correcto: no hay nada nuevo que descubrir).
- El walk de la ifTable tarda **45-90 s** en un CHR cargado (~2.000 sesiones
  PPPoE): el cron tarda ~5-7 min por corrida (5 CHR vivos + 2 caídos) y la
  corrida se solapa con la siguiente si el router se demora.
- Los 10 items legacy de 703 quedan **deshabilitados con su historia**: si
  un ifIndex cambiara, el LLD crearía el item nuevo y el legacy no lo
  seguiría (por eso están deshabilitados y no collectando).
- El diseño **no** aplica a Sitio-B ni a los demás clientes: allí la LLD por
  SNMP walk funciona y no hay por qué cambiar nada.
