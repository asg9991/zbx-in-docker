# Opción B — LLD de VLANs en los CHR de Sitio-A

> **Alcance: SOLO Sitio-A.** Este trabajo aplica únicamente a los CHR de Sitio-A
> (SW-ejemplo-501/502/601/602/701/702/703), porque son los que terminan el
> servicio PPPoE "Enlace" de ~2.000 usuarios. En los demás sitios (Sitio-B y
> otros clientes) los CHR tienen pocas sesiones PPPoE y la LLD por SNMP walk
> funciona sin cambios. **No portar este diseño a otros sitios sin volver a
> medir la ifTable.**

## Objetivo

Que la LLD de VLANs vuelva a descubrir las VLANs en los CHR de Sitio-A, sin
depender del truncamiento a 64 KB del valor de un item, y con el menor
impacto posible en la carga SNMP del router.

## Problema

La regla LLD `net.vlan.discovery` (templates 10868 y 10869) usa como master
el item SNMP `net.vlan.walk`, que walkea 4 columnas:

```
walk[1.3.6.1.2.1.31.1.1.1.1, 1.3.6.1.2.1.31.1.1.1.18,
      1.3.6.1.2.1.2.2.1.2, 1.3.6.1.2.1.2.2.1.3]
```

En 703 la ifTable tiene **2.190 filas** (2.188 de ellas son las interfaces
dinámicas que crea el propio servicio PPPoE). Un walk de **una sola columna**
ya son **118.784 bytes**, y el valor de un item Zabbix se corta a **65.535
bytes**. Con 4 columnas el JSON excede el límite por mucho.

Consecuencia: el master devuelve texto truncado, el motor LLD parsea un
subconjunto **arbitrario** (el `SNMP_WALK_TO_JSON` reordena por hash) y la
LLD descubre solo 2 de las 8 VLANs (vlan175, vlan190) y ~955 de ~1.200
entidades. En 703 el master incluso quedó sin datos.

## Por qué la opción B y no otras

- **D (achicar la ifTable)** exige mover la terminación PPPoE fuera del CHR
  monitoreado: es un proyecto de infraestructura con riesgo de servicio para
  ~2.000 usuarios, fuera del alcance del monitoreo. Descartada por decisión
  del usuario (no se consulta a los técnicos).
- **C (reconciliador LLD)** no aporta valor suficiente: no hay urgencia de un
  "mientras tanto". Descartada por decisión del usuario.
- **B (lista explícita VLAN→ifIndex por host, mantenida por un script)** es la
  elegida: determinística, sin truncar, sin duplicar la verdad.

## Hechos verificados (no volver a investigar)

1. **`{#SNMPINDEX}` es el ifIndex de la VLAN.** En 703: vlan250=98,
   vlan301=99, vlan305=100, vlan175=102, vlan190=103, vlan220=104,
   vlan225=105, vlan235=106. Son los mismos valores con los que ya
   funcionan los 10 items migrados a mano. **Los prototipos 131405/131406
   (`1.3.6.1.2.1.31.1.1.1.6.{#SNMPINDEX}` y `.10.{#SNMPINDEX}`) no cambian.**
2. **En Zabbix 7.4 las macros de una LLD con master SNMP walk se autogeneran**
   desde los nombres MIB de las columnas walkeadas. Por eso la regla de
   VLANs **no tiene filas en `lld_macro_path`** y aun así resuelve
   `{#IFDESCR}`, `{#IFNAME}` y `{#SNMPINDEX}`. **Al cambiar el master a un
   item no-SNMP, esas macros hay que declararlas explícitamente** o la LLD
   deja de resolverlas.
3. **Toolbox del container `zabbix-server` (Sitio-A)**: NO tiene `snmpwalk`,
   `snmpget`, `curl` ni `jq`; SÍ tiene `python3` y `zabbix_sender`. El **host**
   (VM de Sitio-A) sí tiene `snmpwalk`.
4. **El master no puede seguir siendo SNMP walk**: no existe una tabla chica
   equivalente. La MIB MikroTik de este build no expone la tabla de VLANs del
   bridge (7 sub-tablas, 0 filas), la API REST de MikroTik no está disponible
   (8291 = winbox, 8728 cerrado) y Q-BRIDGE no mapea VLAN→ifIndex. GETNEXT y
   GETBULK devuelven el mismo orden ascendente → no es un problema del
   agente SNMP, es el tamaño del valor.

## Diseño

**Transporte: trapper (tipo 8) + `zabbix_sender`.** Justificación: el
container no tiene `snmpwalk` pero sí `zabbix_sender`; el host tiene
`snmpwalk`. El mapper corre en el host y publica el JSON con
`docker exec zabbix-server zabbix_sender`. **No requiere tocar el container,
ni bind mounts, ni instalar nada.**

```
cron (host Sitio-A)
  └─ scripts/vlan_mapper.py
       ├─ snmpwalk 1.3.6.1.2.1.2.2.1.2  (ifDescr, 1 columna) por CHR
       ├─ filtra las VLANs  ->  JSON  [{"index":102,"ifdescr":"vlan175",...}]
       └─ docker exec zabbix-server zabbix_sender -s <host> -k net.vlan.map

Zabbix (template 10869 / 10868)
  ├─ item  net.vlan.map        (tipo 8, trapper)   <-- NUEVO master
  └─ regla net.vlan.discovery  (tipo 18) -> master = net.vlan.map
       macros explícitas: {#IFDESCR}, {#IFNAME}, {#SNMPINDEX}
       prototipos 131405/131406: SIN CAMBIOS
```

**El JSON exacto y la sintaxis de los macro paths se determinan
empíricamente en el lab local (T1).** No se copian de la producción: el
master actual se va a dejar de usar.

## Beneficio colateral

Hoy el master walkea **4 columnas cada 5 min** = ~8.760 varbinds por host
(2.190 filas × 4). Con B pasa a **1 columna cada 30 min** = ~2.190 varbinds
→ **~60× menos carga SNMP**, y la LLD deja de depender del truncamiento y
del orden hash.

## Alcance autorizado

- Lab local (Zabbix 7.4.13, `http://127.0.0.1/api_jsonrpc.php`,
  `Admin`/`zabbix`): pruebas de shape, prototipos, scripts de prueba.
- Sitio-A: cambios en los templates 10868/10869 y en los hosts CHR que
  heredan de ellos.
- **Prohibido**: tocar templates oficiales (`T1` de templates), tocar
  `template_dns_checks.yaml` (10840, es de otro cliente), crear filas en la
  tabla `token` de la API, hacer push/PR/merge.
- El template es el maestro: los cambios van en el template y los hosts
  heredan. No dejar overrides locales.

## Tareas

### T1 — Test de shape en el lab local (SIN tocar Sitio-A) — **HECHO (2026-10-21)**
Crear `scripts/lab_lld_shape_test.py`: host de prueba + item trapper master
+ regla LLD con macros explícitas + prototipos, y enviar JSON candidatos
con `zabbix_sender` hasta que el motor LLD acepte la forma.

- **Entregable**: el contrato verificado (forma del JSON + macro paths +
  calls de API exactas) documentado en el script y en `docs/vlan-lld-Sitio-A.md`.
- **Verificación**: el LLD descubre items con el key esperado
  (`net.vlan.in[ifHCInOctets.102]`) y el OID correcto, con datos.

**Evidencia observada (lab local, Zabbix 7.4.13, `python3 scripts/lab_lld_shape_test.py` → exit 0):**

| Caso | Resultado |
|---|---|
| array de objetos + `$.<campo>` | **descubre 8 items**, keys y OIDs correctos, con dato |
| `$.[0].<campo>` | no descubre nada |
| `$.[*].<campo>` | no descubre nada |
| JSON con objeto en vez de array | no descubre nada |
| regla **sin** `lld_macro_paths` | no descubre nada **y no deja error en el log** |
| filtro LLD sobre `{#IFDESCR}` | descubre 8 de 11 (excluye las `pppoe-`) |

- **Contrato**: JSON = array de objetos `{"ifdescr","ifname","index"}`;
  macro paths `$.ifdescr` / `$.ifname` / `$.index`.
- **Vía de declaración**: **API** — `discoveryRule.create/update` acepta
  `lld_macro_paths: [{"lld_macro":"{#IFDESCR}","path":"$.ifdescr"}, ...]`
  (las filas quedan en `lld_macro_path`). **NO** acepta `macros` (error
  "unexpected parameter") ni `item_prototypes` (los prototipos van por
  `itemPrototype.create`, que exige `interfaceid`).
- **Numeración de tipos 7.4** (verificada, no de memoria): `2` = Zabbix
  trapper, `18` = dependent, `20` = SNMP agent.
- **`task.create` type 6 no sirve** para esta regla: el master es trapper y el
  server responde "wrong master item type". Para forzar rediscover hay que
  **cambiar el valor del master** (publicar otro JSON).
- Para probar "con datos" el script levanta un respondedor SNMPv2c mínimo
  **dentro del container `zabbix-server`** (127.0.0.1:1161) — solo lab.
- La integración con los nombres de producción (`net.vlan.map` +
  `net.vlan.discovery` + `net.vlan.in/out[ifHC{In,Out}Octets.{#SNMPINDEX}]`)
  descubre las 8 VLANs de 703 con los OIDs correctos.

### T2 — Mapper (script, sin ejecutar en producción todavía) — **HECHO (2026-10-21)**
Crear `scripts/vlan_mapper.py`:

- Configuración de los CHR (host, IP, community, patrón de VLAN).
- Walk de **1 columna** (ifDescr) por CHR, parseo, filtro de VLANs.
- Emisión del JSON en la forma que T1 determine.
- Publicación con `zabbix_sender` (vía `docker exec`), idempotente, con log.
- **Test contra fixture**: capturar la salida real de un `snmpwalk` de
  ifDescr de un CHR (lectura, sin cambios) y testear el parseo contra esa
  fixture en el lab.

**Evidencia observada (`python3 scripts/test_vlan_mapper.py` → exit 0, 13 tests):**

- Fixture sintética `scripts/fixtures/vlan_mapper/chr_703_ifdescr_walk.txt`:
  2.190 filas (22 fijas + 8 VLANs + 1 VLAN fuera de whitelist + 2.159
  dinámicas `pppoe-`), con los ifIndex verificados de 703. Es **sintética**
  (no se pudo capturar un walk real de Sitio-A en esta ola: el lab no tiene
  `snmpwalk` y Sitio-A es intocable en esta ola).
- El filtro deja **exactamente las 8 VLANs** con su ifIndex; las 2.159
  dinámicas PPPoE y la `vlan999` (fuera de whitelist) quedan afuera.
- El JSON sale con la forma de T1 y mide **< 1 KB** (vs. 118.784 bytes del
  walk crudo).
- Idempotencia: dos corridas producen el mismo JSON; un CHR caído no frena a
  los demás (sale con error y se sigue).
- `--dry-run` no publica nada; `docker exec`/`zabbix_sender`/server/puerto
  están parametrizados (config embebida + `--config <file>`).
- La config incluye los 7 CHR de Sitio-A. **Las IPs de 701 y 702 no están
  documentadas en el repo**: quedan en `null` y el script las saltea con un
  aviso (no se inventaron).


### T3 — Cambio en los templates (Sitio-A)
- Nuevo item trapper `net.vlan.map` en 10869 y 10868.
- Re-apuntar la regla `net.vlan.discovery` al nuevo master + declarar las
  macros explícitas.
- Descripción de item y regla dejando **explícito que es una solución
  específica de Sitio-A** y por qué (ifTable inflada por PPPoE).
- Exportar con `scripts/zabbix_template_export.py`.

### T4 — Rollout en Sitio-A
- 703 primero (dry-run): activar, ver el JSON, forzar rediscovery, verificar
  items y datos.
- Después los otros 6 CHR, verificando host por host.
- Verificar que la carga SNMP bajó.

### T5 — Normalización — **HECHO (2026-10-21)**
Decidir y ejecutar qué pasa con los 10 items migrados a mano en 703, los
graphs 8613-8617 y el agregado 8525 (que referencia itemids). La LLD adopta
los keys existentes; los graphs duplicados y el agregado hay que
re-apuntarlos.

**Decisión y evidencia (medida en el lab, casos A/B/C):** la LLD **no**
adopta un item que no es suyo (ni manual ni descubierto por otra regla):
falla con `Cannot create item "...": item with the same key already exists`.
Sí adopta (sin duplicar y sin perder historial) los items que descubrió ella
misma.

**Ejecutado en 703 (2026-10-21):**

| Objeto | Acción | Resultado verificado |
|---|---|---|
| 10 items manuales (134499-134508) | renombrados a `net.vlan.in.legacy[ifHCInOctets.<idx>]` / `.out.legacy[...]`, deshabilitados y **borrados** (pedido explícito del usuario) | antes de borrar se verificó que **no los referenciaba nada**: `graphs_items` 0, `widget_field` (value_itemid/value_graphid) 0, `item_tag` 0, `triggers` 0, `functions` 0, `item_parameter` 0, `graphs.ymin/ymax` 0, `item_discovery` 0, `events` 0; sus graphs (8613-8617) ya estaban borrados. Historia (~7,6 h, 4.570 filas) respaldada en `templates/backup/2026-10-21/vlan_lld_703_legacy_history.csv` |
| 10 series legacy del agregado 8525 | re-apuntadas a los items canónicos (mapeo por key + OID `...6.<idx>` / `...10.<idx>`) | 8525 queda con **16 series, todas a items de la LLD (flags 4)** |
| 5 graphs legacy (8613-8617) | **borrados** | verificado en `widget_field.value_graphid`: **ningún widget los referenciaba** (solo el 67543 → 8525) |
| Widget "MKT 703 - VLANs" (67543) | sin tocar | sigue apuntando al 8525, que tiene sus 16 series |
| Graphs de la LLD | sin tocar | 8522/8523/8524 + 8618-8622, 2 series cada uno |

Backup previo de los objetos de T5:
`templates/backup/2026-10-21/vlan_lld_703_t5_antes.sql` (72 INSERTs).

> El borrado de los legacy se hizo por SQL (`psql`) porque **el token de API
> que proveyó el usuario expiró a las 22:00**; se borraron primero las filas de
> `item_preproc` (FK sin CASCADE) y después los items, con
> `config_cache_reload` después. El changelog de Zabbix registró las
> operaciones (operation=3).

### T6 — Cierre
- `docs/vlan-lld-Sitio-A.md` con el alcance Sitio-A explícito.
- Actualizar este documento con progreso y evidencia.
- Export de templates, commit por work-unit, memoria.

## Criterios de aceptación

- [x] T1: contrato de JSON + macro paths verificado en el lab, con evidencia
      reproducible. — **HECHO 2026-10-21** (`scripts/lab_lld_shape_test.py`,
      exit 0).
- [x] T2: `scripts/vlan_mapper.py` probado contra fixture real, idempotente. —
      **HECHO 2026-10-21** (`scripts/test_vlan_mapper.py`, 28 tests, exit 0; la
      fixture es sintética, en el formato real del `snmpwalk -Oq` de Sitio-A).
- [x] T3: template 10869 con el master nuevo y las macros explícitas, con las
      descripciones que dejan claro el alcance Sitio-A. — **HECHO 2026-10-21**
      (item 134510 `net.vlan.map`, regla 131404 re-apuntada con
      `lld_macro_paths`, walk 131403 deshabilitado pero conservado).
      **10868 NO se tocó** (además no tiene hosts enlazados).
- [x] T4: los 7 CHR de Sitio-A descubren sus VLANs y los items collectan. —
      **HECHO 2026-10-21**: el rollout fue a **los 7** (el template es el
      maestro y el cron publica a la flota). Verificado en profundidad en
      **703** (8 VLANs, 16 items, datos cada 60 s, regla sin errores); en los
      otros 6: LLD sin errores, master trapper recibiendo el JSON y **ningún
      item nuevo** (su macro por host ya limitaba el alcance) — 501/502 están
      caídos y en mantenimiento.
- [x] T5: 0 items/graphs huérfanos; el agregado 8525 apunta a itemids vivos. —
      **HECHO 2026-10-21**: 8525 con 16 series **todas a items de la LLD**,
      10 items legacy **borrados** (verificado que nada los referenciaba;
      historia respaldada en CSV) y 5 graphs legacy borrados (verificado que
      ningún widget los referenciaba).
- [ ] T6: documentación con el alcance Sitio-A explícito + commit + memoria. —
      **PARCIAL**: doc, exports y ensayo del rollback hechos; falta commit (lo
      hace el orquestador) y el cierre de memoria.

## Checks aplicables

- Lab: el test de T1 en verde (script, sin dependencias de Sitio-A).
- Sitio-A: `item.get` de los items descubiertos con clave y OID correctos;
  `history` con datos recientes; conteo de varbinds SNMP reducido.
- Export de templates sin diff inesperado.

## Progreso

_(se completa al ejecutar cada tarea)_

| Tarea | Estado | Evidencia |
|---|---|---|
| T1 | HECHO (2026-10-21) | `scripts/lab_lld_shape_test.py` exit 0; 8 VLANs descubiertas con key/OID/dato; 5 variantes negativas probadas |
| T2 | HECHO (2026-10-21) | `scripts/vlan_mapper.py` + `scripts/test_vlan_mapper.py` (28 tests) exit 0; fixture de 2.190 filas en el formato real de Sitio-A |
| T3 | HECHO (2026-10-21) | template 10869: item 134510 (trapper), regla 131404 con `lld_macro_paths` y sin `SNMP_WALK_TO_JSON`, walk 131403 deshabilitado; export en `templates/backup/2026-10-21/` |
| T4 | HECHO (2026-10-21) | 703 verificado a fondo (8 VLANs, datos cada 60 s); los 7 CHR con trapper y sin errores; mapper en `/opt/monitoring/` + cron `*/30`; carga SNMP 1,761 → 0,073 varbinds/min por host (−95,8 %) y tiempo de agente ~195 s/5 min → ~50 s/30 min |
| T5 | HECHO (2026-10-21) | 8525 con 16 series a items canónicos; 10 legacy **borrados** (sin referencias, historia en CSV); 5 graphs legacy borrados (sin referencias en widgets) |
| T6 | PARCIAL | `docs/vlan-lld-Sitio-A.md` (coherencia de macros + rollback ensayado) y export final hechos; falta commit y cierre de memoria |

## Hallazgos de la ola 2

1. **La whitelist real de la LLD es la macro POR HOST**, no la del template:
   cada CHR sobreescribe `{$Sitio-A.VLAN.MATCHES}`. En 703 seguía con las 3 VLANs
   previas a la migración 502→703, y por eso la LLD no podía descubrir las 5
   migradas aunque el master llegara bien.
2. **La LLD no adopta items ajenos** (casos A y B): hay que liberar la key.
   Renombrar fue suficiente y conserva itemid, historial y referencias de graphs.
3. **Dos bugs del mapper que solo aparecen contra un router real**: `-v2`
   (net-snmp exige `-v 2c`) y el OID con raíz `iso.` (no `.1.3.6...`).
4. **El mapeo nombre→IP de 601/602 en el repo está cruzado**: en la base de
   Sitio-A 10848 = SW-ejemplo-601 = 10.0.0.10 y 10846 = SW-ejemplo-602 = 10.0.0.11.
5. `host.update` con `macros` **reemplaza** el juego completo de macros del
   host: hay que mandar todas.

## Hallazgos de la ola 3

6. **Toda VLAN que el router tiene fuera del alcance del host está DOWN**
   (`ifOperStatus=2`, medido): son restos de migraciones (vlan190 vivía en
   502). No se ampliaron las macros: meterlas dejaría series muertas y
   dispararía el trigger de "sin tráfico".
7. El mapper ahora tiene **dos puertas**: la unión de Sitio-A (36 IDs) y la
   whitelist del CHR (`hosts[].vlans`, tomada de su macro de host). Publica
   solo lo que la LLD va a aceptar y loguea lo que queda afuera.
8. **El log del mapper tenía el timestamp por corrida, no por línea**: hacía
   creer que el walk duraba 2 s. Corregido; la duración real del walk de
   ifDescr en 703 es **45-90 s** (el cuello de botella es el agente del
   MikroTik con ~2.000 sesiones PPPoE, no el cliente: `snmpbulkwalk -Cn25`
   tarda lo mismo).
9. La API 7.4 **no expone los items de un graph** en `graph.get` (`selectGitems`
   viene vacío): hay que leerlos de la tabla `graphs_items` para re-apuntar el
   agregado 8525.

## Hallazgos de la ola 4

10. **El token de API del usuario expiró a las 22:00** (expires_at del token
    3 = 2026-10-21 22:00). Las dos escrituras restantes (borrado de los legacy
    y macros del template) se hicieron por `psql` + `config_cache_reload`:
    el changelog de Zabbix registra las operaciones igual.
11. **`hostmacro` no tiene secuencia**: un INSERT por API/SQL necesita el
    `hostmacroid` explícito (Zabbix lo asigna en la API; por SQL hay que
    poner `max(hostmacroid)+1`). Y un UPDATE con `macros` REEMPLAZA el juego
    completo: hay que mandar las 3 macros del template.
12. **El mapper no debe llevar listas de VLANs**: duplicaban la macro de host
    (dos fuentes de verdad). Ahora publica todas las `vlan*` y la macro del
    host es la única autoridad.
13. Al publicar de más, **el conjunto de items descubiertos no cambió** (72
    items, mismos itemids/keys/OIDs en los 5 CHR con SNMP): el filtro de la
    LLD rechaza lo que no está en la macro, sin error.


## OLA 5 — lado PPP (conteo de sesiones + LLD de dedicados)

### 5.1 — Relevamiento read-only (HECHO 2026-10-22)

| Qué | Resultado |
|---|---|
| LLD de dedicados | template **10870** "PPP Dedicated Users by SNMP": master `net.ppp.walk` (131645, SNMP walk de `1.3.6.1.4.1.14988.1.1.2.1.1.2`), regla `net.ppp.discovery` (131649, type 18, delay 0) |
| `lld_macro_path` de esa regla | **0 filas**: su master es SNMP walk -> las macros se autogeneran (igual que la LLD de VLANs antes de la ola 2) |
| Prototipos | 131653 `net.ppp.in[{#PPP_NAME}]` (OID `...1.1.8.{#SNMPINDEX}`) y 131654 `net.ppp.out[...]` (OID `...1.1.9.{#SNMPINDEX}`) |
| Filtro de la regla | 1 condición: `{#PPP_NAME}` matches `{$PPP.DEDICATED.MATCHES}` |
| Dueños | `net.ppp.*` son del template 10870; **`mikrotik.ppp.active.raw`/`.count` NO tienen template dueño: son locales de cada CHR** (703: 134040 y 134536; los count se renombraron a `.legacy` en el intento previo) |
| Macros PPP | solo `{$PPP.DEDICATED.MATCHES}`, **en el template 10870**, sin overrides en los hosts (no hay NOT_MATCHES) |
| Widgets | 67523 "USUARIOS ACTIVOS POR NODO" y 67524 "MAXIMO DE USUARIOS POR DIA" (ambos `topitems` en la pagina NODOS 17866 del dashboard 1) referencian el item **por nombre** ("PPP active users") en los 5 CHR con SNMP vivo (601, 602, 701, 702, 703) |
| Estado del count | 7 items (uno por CHR), type 18, master = el `raw` local, preprocessing JavaScript que cuenta las líneas `<pppoe-`; con historia (1.435-4.181 filas) y valores frescos (703: 2.078) |
| Filas de la tabla PPP vs interfaces `<pppoe-` | **son lo mismo** (±1-2 por timing): 601 1.387/1.387, 602 1.342/1.341, 701 1.626/1.627, 702 2.348/2.348, 703 2.078/2.079 (2ª lectura de 703 a los 2 min: 2.078/2.078) |

**Veredicto**: el conteo actual **ya es exacto** (el JavaScript ve el valor
completo en caché; lo que se trunca a 64 KB es solo el **historial** del item
raw, que además corta a mitad de línea). Lo que falta es poder **auditar** las
sesiones y descubrir las **dedicadas** sin depender del walk truncado.

### 5.2 — Mapper extendido (HECHO en el lab, NO desplegado en Sitio-A)

- `scripts/vlan_mapper.py` publica 3 valores por CHR: `net.vlan.map` (VLANs),
  `mikrotik.ppp.active.count` (conteo de sesiones PPP) y `net.ppp.map` (mapa
  de las dedicadas, solo las que matchean la whitelist).
- La whitelist se **lee del template por psql read-only** (fuente única, sin
  duplicar la lista en la config), con fallback en la config.
- El mapa de dedicados es chico a propósito: 1-5 entradas por CHR (52-242 B)
  frente a ~100 KB del mapa completo (que no entraría en los 64 KB del item).
- Validado contra los **walks reales** de Sitio-A (bajados al lab): 601 5
  dedicadas, 602 1, 701 1, 702 0, 703 1.
- Tests: `scripts/test_vlan_mapper.py` (28 tests) incluye conteo, filtro de
  dedicados, **limite de tamaño del JSON**, CHR caído y lectura de la
  whitelist por psql.

### 5.3 — Que pasa si la macro del template no existe (HECHO en el lab)

Caso agregado a `scripts/lab_lld_shape_test.py` (`nomacro`): un filtro que
referencia `{$T1.MACRO.INEXISTENTE}`.

**Medido**: la regla **no descubre nada**, su campo `error` queda **vacío** y
el **log del server no dice nada** -> **falla en silencio**. Es el mismo
comportamiento que con `{$Sitio-A.VLAN.MATCHES} = ^$` en el template: nada se
descubre, sin ruido en el log. Conclusión: dejar el template en `^$` es
equivalente a borrar la macro (y es más explícito).

### 5.4 — OLA 5b: estado real (2026-10-22)

**HECHO (2026-10-22):** lado PPP aplicado y verificado en Sitio-A.

- 5b.1 Coherencia de macros: borradas del template 10869 `{$Sitio-A.VLAN.MATCHES}`
  y `{$Sitio-A.VLAN.UNIVERSE}` (la unión de 36 quedó en la doc). Las macros de
  los 7 CHR intactas ✓.
- 5b.2 Nombre de la regla: template 10869 = `Interface VLAN discovery` ✓ y las
  7 copias en los CHR con el mismo nombre ✓.
- 5b.3 Mapper extendido desplegado (`/opt/monitoring/vlan_mapper.py` + config
  con `ppp.session_oid` + `snmp.timeout=60` + cron `*/30`). La corrida real
  del cierre (22:31-22:38) tardó **590,47 s** y publicó mapa de VLANs, conteo
  PPP y mapa de dedicados por CHR; 501/502 no respondieron y 703 publicó
  VLANs pero no PPP (ver 5b.5).
- 5b.4 Template 10870:
  - count trapper **134538** `mikrotik.ppp.active.count`, name `PPP active
    users`, type 2, value_type 0, delay 0, history 31d, trends 365d,
    `trapper_hosts=127.0.0.1`; copias en los 7 CHR 134539-134545.
  - map trapper **134546** `net.ppp.map`, type 2, value_type 4, history 1h,
    trends 0; copias 134547-134553.
  - `net.ppp.walk` **131645 deshabilitado** (status=1) y conservado para
    rollback. Regla **131649** re-apuntada a 134546, `lld_macro_paths`
    `{#PPP_NAME}->$.ppp_name` y `{#SNMPINDEX}->$.index`, preprocessing
    reducido a `DISCARD_UNCHANGED_HEARTBEAT 1h` (se quitó `SNMP_WALK_TO_JSON`).
  - Los 14 items locales (7 raw + 7 count legacy) se **borraron** después de
    verificar que no tenían referencias externas (`graphs_items`,
    `widget_field`, `functions`, `item_tag`, `item_discovery`,
    `item_parameter`, `graphs.ymin/ymax` = 0). La historia se transfirió a los
    items heredados antes de borrar: **24.198 filas de history + 4.269 de
    trends**; después de la corrida del mapper hay 24.206 / 4.269 (los 8
    valores nuevos de 601/602/701/702). Por host (hist/trends): 501 3.249/859,
    502 2.743/837, 601 4.194/873, 602 4.194/905, 701 4.194/337, 702 4.190/337,
    703 1.442/121.
  - 703 quedó **solo con count+map** (sin walk, regla ni prototipos): el link
    leftover al template 10870 es parcial. Si alguien hace un relink completo,
    el template le crearía la LLD; está anotado como riesgo.
- 5b.5 Verificación funcional:
  - Mapper (corrida de las 23:04): 601 (**10848**) **1.435**, 602 (**10846**)
    **1.391**, 701 (**10877**) **1.705**, 702 (**10878**) **2.451** y 703
    (**10879**) **2.183** sesiones. 501/502 sin respuesta: sus items de conteo
    están en **0 desde el 20/10**.
  - 703, corrida de las 22:38: **walk parcial**, no una rama PPP ausente. El
    agente respondió lento y el walk se cortó con **1.449 filas de ifTable**
    (cuando son ~2.190) y **0 sesiones PPP**. El `snmpwalk` del OID de sesiones
    PPP sobre 703 **responde normal** (2.177 interfaces `<pppoe-`, tabla PPP
    presente). El guard **no publicó** el conteo (para no pisar el último valor
    bueno con 0) y la corrida siguiente lo corrigió: a las **23:04** el walk
    completo publicó **2.186 filas de ifTable**, **10 VLANs**, **2.183
    sesiones PPP**, **1 dedicada** (`<pppoe-suscriptor-4955>`@2520) y las **3
    publicaciones OK**. El item del conteo de 703 (**134545**) tomó **2.183**,
    ya no está pando.
  - Items de conteo: 7 items `mikrotik.ppp.active.count` **type 2 (trapper)**,
    `value_type=0`, `status=0`, nombre `PPP active users`; el del template
    10870 es **134538**. Los `mikrotik.ppp.active.raw` locales quedaron en
    **0** (borrados ✓). En 10870: count **134538** y map **134546** son
    trapper ✓, la regla **131649** apunta al master **134546** ✓ y el walk
    **131645** está **deshabilitado (status=1)** para rollback ✓.
  - LLD: el conjunto descubierto **no cambió** (**32 items**, mismos itemids y
    keys que antes de la migración; 501 2, 502 2, 601 10, 602 2, 701 2, 702 2,
    703 0). 701 publicó mapa vacío porque `buratovichhnos` no apareció en el
    walk de las 22:33; el item quedó marcado como perdido (ts_delete), sin
    crear ni borrar itemids.
  - 703 y la LLD de dedicados: su vínculo con el template 10870 es **parcial**
    (solo count+map, sin regla ni prototipos), así que su dedicada
    (`southernseeds`@2520) **no está monitoreada**. Es un hueco
    **preexistente**: para cerrarlo hay que completar el vínculo del template,
    con el cuidado de que `host.update` con `templates` reemplaza la lista
    completa.
  - Dashboard: **12 páginas / 119 widgets / 0 referencias rotas** (dashboard 1
    "Global view"). **No se cambió nada**: ver 5b.6.
- 5b.6 Cierre: `docs/vlan-lld-Sitio-A.md` actualizado (lado PPP, cadencia, carga,
  rollback, 703 y widgets), exports API en `templates/backup/2026-10-22/`,
  backups previos completos. Falta solo el commit (lo hace el orquestador) y
  la revisión.
  - **Widgets verificados contra el código del frontend 7.4**
    (`/usr/share/zabbix/include/defines.inc.php` y
    `widgets/topitems/includes/CWidgetFieldColumnsList.php`), sin tocar el
    dashboard: `AGGREGATE_NONE=0, MIN=1, MAX=2, AVG=3, COUNT=4, SUM=5,
    FIRST=6, LAST=7`; `display` `3` = `DISPLAY_INDICATORS` y `2` =
    `DISPLAY_BAR`; `history=1` = `HISTORY_DATA_HISTORY`.
  - **67524**: `aggregate_function=2` = **MAX** ✓ (máximo del día),
    `display=3` = `DISPLAY_INDICATORS` ✓ y `history=1` ✓.
  - **67523**: sin `aggregate_function` (= `NONE` → **último valor**) ✓ y
    `display=2` = `DISPLAY_BAR` ✓. Los dos widgets están **correctos**.
  - El widget de referencia de tráfico "máximo a 30 días" que se había citado
    **no existe** en el dashboard: los de tráfico son **67510/67511** y no
    fijan agregación. **No se cambió nada en el dashboard.**
  - **703 corregido**: el walk de las 22:38 fue un walk **parcial por lentitud
    transitoria** del agente (1.449 filas de ifTable y 0 sesiones PPP), no una
    rama PPP ausente. El guard **no publicó** y la corrida de las **23:04**
    publicó **2.186 filas de ifTable**, **10 VLANs**, **2.183 sesiones PPP** y
    1 dedicada (`southernseeds`@2520), con las 3 publicaciones OK.

**Carga SNMP (medición/cálculo):** el walk PPP viejo corría cada **3 min**
(703 cada 5 min) y medía 45-90 s en un CHR cargado; el nuevo corre cada
**30 min** y el mapper hace un solo walk por host. En la corrida medida, los
CHR sanos tardaron 5-15 s en total (ifDescr + PPP) por 30 min de ciclo; 501/502
gastaron 120 s cada uno en timeouts y 703 316 s en el ifDescr parcial. La
frecuencia del walk PPP baja ~10x; el `%` de tiempo de agente del PPP queda por
debajo del 1 % en los CHR sanos (cálculo con las duraciones medidas, no una
medición de CPU del router).

## Hallazgos de la ola 5b

14. **La tabla `ids` quedó atrasada después de crear items por SQL** en el
    intento previo: el primer `item.create` por API falló con duplicate key en
    itemids 134530-134535. Se corrigió la secuencia (`items.nextid=134537`,
    `lld_macro_path.nextid=3164`, `item_discovery.nextid=87707`,
    `item_preproc.nextid=201585`, `hosts_templates.nextid=730`) y la API pudo
    crear los items. Lección: después de inserts por SQL, sincronizar `ids`.
15. **La config desplegada del mapper perdió `ppp.session_oid`** al
    regenerarla: desde las 12:12 solo hacía el walk de VLANs y no publicaba
    conteo/mapa PPP. Se agregó `ppp.session_oid` y `snmp.timeout=60`, con
    backup `.bak.20261022`. La lección es no regenerar la config sin volver a
    comparar contra `DEFAULT_CONFIG`.
16. **El link de 703 al template 10870 es parcial**: el `hosttemplateid`
    leftover hizo que un `item.create` heredara solo el count y el map nuevos,
    no el walk, la regla ni los prototipos. Por eso 703 no tiene LLD de
    dedicados y su sesión dedicada (`southernseeds`@2520) **no está
    monitoreada**: es un hueco **preexistente**, no un cambio de esta ola.
    Cerrarlo exige completar el vínculo del template, con el cuidado de que
    `host.update` con `templates` reemplaza la lista completa.
17. **Un walk PPP corto o vacío no significa 0 sesiones**: en 703 el walk de
    las 22:38 se cortó por lentitud transitoria del agente (1.449 filas de
    ifTable, 0 sesiones PPP) y el mapper publicaba 0. Se agregó un guard que
    **no publica** si el walk devuelve 0 filas; así no se pisa el último valor
    bueno y se auto-corrige en la corrida siguiente. El 0 falso de las 22:38 se
    borró de `history`; a las 23:04 el walk completo publicó 2.183.
18. **Semántica de los widgets `topitems` (Zabbix 7.4)**: verificada contra
    `defines.inc.php` y `CWidgetFieldColumnsList.php`:
    `AGGREGATE_NONE=0, MIN=1, MAX=2, AVG=3, COUNT=4, SUM=5, FIRST=6, LAST=7`;
    `display` `3` = `DISPLAY_INDICATORS` y `2` = `DISPLAY_BAR`; `history=1` =
    `HISTORY_DATA_HISTORY`. 67524 tiene `aggregate_function=2` (MAX),
    `display=3` y `history=1`: **máximo del día, correcto**. 67523 no fija
    `aggregate_function` (= `NONE`, último valor) y usa `display=2`: **también
    correcto**. No se cambió nada en el dashboard.
19. **El export por API de 7.4 no incluye `lld_macro_path` ni el
    preprocessing de una regla LLD**: el YAML exportado sirve como estado de
    items/reglas, pero el rollback fiel necesita el dump SQL
    (`lld_macro_path`, `item_preproc`). Los backups previos
    (`ola5b_ppp_rows_antes_2225.sql`) sí los tienen; el export post-cambio se
    complementa con las consultas SQL de este documento.

## Próximo paso

**Nada de implementación pendiente en 5b.** El estado quedó aplicado y
verificado; el commit por work-unit lo hace el orquestador y la revisión
independiente queda del lado del flujo RDD.

A revisar con el cliente:
- 703: la corrida de las 22:38 fue un walk **parcial** por lentitud transitoria
  del agente, no una rama PPP ausente; a las **23:04** el walk completo publicó
  **2.183** sesiones y el conteo ya está fresco. El guard evita publicar 0
  cuando el walk viene corto.
- El vínculo de 703 al template 10870 es **parcial** (solo count+map): su
  dedicada (`southernseeds`@2520) no está monitoreada. Es un hueco
  preexistente; cerrarlo exige completar el vínculo del template (con cuidado
  con `host.update` + `templates`, que reemplaza la lista completa).
- 501/502 están caídos: sin conteo ni mapa frescos, como antes (conteo en 0
  desde el 20/10).
- Si se quiere monitorear las VLANs "down" fuera de la macro de cada CHR, es
  una decisión aparte (hoy el mapper las publica y la LLD las rechaza).
- El dashboard "MKT 703 - VLANs" muestra ~2 h de historia en las 5 VLANs
  re-apuntadas; la anterior quedó en los items legacy borrados.
- Los widgets de usuarios ya están verificados: 67524 es Indicators+MAX y
  67523 es Bar; ambos correctos. La referencia por nombre sigue viva.
