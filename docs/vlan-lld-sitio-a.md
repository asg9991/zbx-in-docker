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
JSON chico y exacto con las VLANs. Beneficio colateral: la carga SNMP de la
tabla de interfaces baja de ~13.100 varbinds/min (4-6 columnas cada 5 min) a
~2.190 (1 columna cada 30 min).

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

Zabbix (template 10869 / 10868)
  ├─ item  net.vlan.map         (tipo 2 = Zabbix trapper en la API 7.4)
  └─ regla net.vlan.discovery   (tipo 18, delay 0, master = net.vlan.map)
       macros explicitas: {#IFDESCR}, {#IFNAME}, {#SNMPINDEX}
       prototipos 131405/131406: SIN CAMBIOS
```

El container `zabbix-server` de Sitio-A **no tiene `snmpwalk`** (sí `python3` y
`zabbix_sender`); el **host** sí. Por eso el mapper corre en el host y publica
con `docker exec`. No hace falta tocar el container, ni bind mounts, ni
instalar nada.

## Puesta en marcha (ola 2, en Sitio-A)

1. Copiar `scripts/vlan_mapper.py` al host de Sitio-A (por ejemplo
   `/opt/monitoring/vlan_mapper.py`).
2. Completar la config: la IP de **SW-ejemplo-701** y **SW-ejemplo-702** no está
   documentada en el repo y hoy el script las saltea con un aviso. Verificar
   además el mapeo nombre→IP de los 7 CHR contra el inventario real antes de
   publicar.
3. Probar sin publicar nada:

   ```bash
   python3 /opt/monitoring/vlan_mapper.py --dry-run
   ```

   Debe imprimir un JSON por CHR, del tipo:

   ```
   [{"ifdescr":"vlan250","ifname":"vlan250","index":98}, ...]
   ```

4. Instalar el cron (host Sitio-A):

   ```cron
   */30 * * * * /usr/bin/python3 /opt/monitoring/vlan_mapper.py >> /var/log/vlan_mapper.log 2>&1
   ```

5. Verificar en Zabbix que el item `net.vlan.map` recibe valor y que la LLD
   descubre las 8 VLANs de 703 con sus keys y OIDs.

## Rollback

El diseño es reversible en dos pasos, sin tocar los prototipos:

| Paso | Acción | Efecto |
|---|---|---|
| 1 | Quitar el cron del mapper | la LLD se queda con el último JSON publicado (los items descubiertos siguen collectando) |
| 2 | Re-apuntar la regla `net.vlan.discovery` al master SNMP `net.vlan.walk` y borrar los `lld_macro_paths` | vuelve el comportamiento anterior (con el truncamiento de 64 KB) |

Los items ya descubiertos (`net.vlan.in/out[ifHC{In,Out}Octets.<idx>]`) **no se
borran**: la LLD los adopta por key cuando vuelve a descubrir las mismas
VLANs. Si hubiera que purgar la discoveries, primero re-apuntar los graphs
(los graphs apuntan a itemids concretos).

## Items y reglas involucrados

| Objeto | Dónde | Referencia |
|---|---|---|
| `net.vlan.walk` (master SNMP, 4 columnas) | template 10869 | itemid **131403** |
| `net.vlan.discovery` (regla LLD) | template 10869 | itemid de la regla (ver query) |
| `net.vlan.in[ifHCInOctets.{#SNMPINDEX}]` | prototipo, template 10869 | itemid **131405** |
| `net.vlan.out[ifHCOutOctets.{#SNMPINDEX}]` | prototipo, template 10869 | itemid **131406** |
| `net.vlan.map` (master trapper nuevo) | template 10869 y 10868 | itemid **nuevo** (al crearlo en la ola 2) |

Los IDs de itemid salen del repo en `odd/tasks/chr-snmp-walk-carga.md`
(prototipos 131405/131406) y `templates/backup/2026-10-20/`. Para el itemid de
la regla y el del master nuevo, consultarlos en vivo:

```sql
SELECT itemid, hostid, key_, type, master_itemid
FROM items
WHERE key_ IN ('net.vlan.walk', 'net.vlan.discovery', 'net.vlan.map');
```

En 703, los 10 items de VLAN migrados a mano (5 VLANs × in/out) tienen las
mismas keys que produce la LLD, así que la LLD los **adopta** en vez de
duplicarlos.

## Verificación

```bash
python3 scripts/test_vlan_mapper.py      # exit 0 — parser, filtro, payload, idempotencia
python3 scripts/lab_lld_shape_test.py     # exit 0 — contrato LLD verificado en el lab
```

El test del mapper corre **sin red** contra la fixture sintética
`scripts/fixtures/vlan_mapper/chr_703_ifdescr_walk.txt` (2.190 filas que
replican la `ifTable` de un CHR de Sitio-A: 8 VLANs con los ifIndex verificados +
2.159 interfaces dinámicas PPPoE).

## Límites conocidos

- El mapper publica **solo** VLANs cuyo ID está en la whitelist de Sitio-A
  (la misma que usa `{$Sitio-A.VLAN.MATCHES}`). Una VLAN nueva hay que
  agregarla ahí.
- Si un CHR no responde, el mapper **no publica** ese host (para no vaciar su
  LLD) y sigue con los demás.
- La IP de 701 y 702 está pendiente de confirmar.
- El diseño **no** aplica a Sitio-B ni a los demás clientes: allí la LLD por
  SNMP walk funciona y no hay por qué cambiar nada.
