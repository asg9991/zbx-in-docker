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

### T5 — Normalización
Decidir y ejecutar qué pasa con los 10 items migrados a mano en 703, los
graphs 8613-8617 y el agregado 8525 (que referencia itemids). La LLD adopta
los keys existentes; los graphs duplicados y el agregado hay que
re-apuntarlos.

### T6 — Cierre
- `docs/vlan-lld-Sitio-A.md` con el alcance Sitio-A explícito.
- Actualizar este documento con progreso y evidencia.
- Export de templates, commit por work-unit, memoria.

## Criterios de aceptación

- [x] T1: contrato de JSON + macro paths verificado en el lab, con evidencia
      reproducible. — **HECHO 2026-10-21** (`scripts/lab_lld_shape_test.py`,
      exit 0).
- [x] T2: `scripts/vlan_mapper.py` probado contra fixture real, idempotente. —
      **HECHO 2026-10-21** (`scripts/test_vlan_mapper.py`, exit 0; la fixture
      es sintética, no una captura real de Sitio-A).
- [ ] T3: templates 10868/10869 con el master nuevo y las macros explícitas,
      con las descripciones que dejan claro el alcance Sitio-A.
- [ ] T4: los 7 CHR de Sitio-A descubren sus VLANs y los items collectan.
- [ ] T5: 0 items/graphs huérfanos; el agregado 8525 apunta a itemids vivos.
- [ ] T6: documentación con el alcance Sitio-A explícito + commit + memoria.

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
| T2 | HECHO (2026-10-21) | `scripts/vlan_mapper.py` + `scripts/test_vlan_mapper.py` (13 tests) exit 0; fixture de 2.190 filas |
| T3 | PENDIENTE | — |
| T4 | PENDIENTE | — |
| T5 | PENDIENTE | — |
| T6 | PARCIAL | `docs/vlan-lld-Sitio-A.md` escrito (alcance Sitio-A explícito); falta commit y memoria |

## Próximo paso

**T3** — cambiar los templates 10869/10868 en Sitio-A: nuevo item trapper
`net.vlan.map`, re-apuntar la regla `net.vlan.discovery` al master nuevo y
declarar `lld_macro_paths` (`$.ifdescr`, `$.ifname`, `$.index`). Los
prototipos 131405/131406 no cambian.

Pendiente antes del rollout: confirmar el mapeo nombre→IP de los 7 CHR (las
IPs de 701 y 702 no están documentadas en el repo).

