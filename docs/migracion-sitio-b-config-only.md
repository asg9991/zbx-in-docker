# Migracion Sitio-B MySQL -> Postgres (config-only, sin history/trends) — Pipeline dos dumps

Fecha: 2026-09-19
Origen: Zabbix 7.0.29 / MySQL 8.0.45 — 10.64 GiB total (history_uint 7.17 GiB, trends_uint 1.89 GiB, history 1 GiB) — 79 hosts habilitados (429 totales con templates), 349 templates, 26 529 items, 11 086 triggers, 47 discovery rules — ~46 NVPS
Destino: zbx-in-docker 7.4.13 / Postgres 15 — VM nueva (SSH :14422, HTTP Fase1 :8080) -> corte 2026-09-28 a 200.114.104.38 — DATA_DIR=/opt/monitoring/data (volumen 248G LV / 250G thin verificado 2026-09-19 via lsblk)
Disco: VM nueva 248G LV (250G thin) — verificado `lsblk` 2026-09-19; pre-chequeo `df -h /opt/monitoring/data >=50G libres`

> **Aclaracion de alcance — Sitio-A como referencia de metodo solamente**
> La validacion lab con dumps de Sitio-A (2026-09-10 / 2026-09-15) es referencia de metodo
> probado (dos dumps + MySQL temporal + pgloader). **Este documento se ejecuta
> exclusivamente sobre dumps frescos de Sitio-B** via SSH :14422. No se reutilizan
> dumps de Sitio-A en produccion de Sitio-B.

## 1. Pipeline dos dumps (config-only) — Stremeado sobre SSH

`--ignore-table` excluye tambien el CREATE: por eso se dumpea schema aparte.
`--single-transaction --quick --no-tablespaces` evita bloqueo y staging en /tmp.
`gzip -t` es gate obligatorio antes de pgloader.

```bash
STAMP=$(date +%Y%m%d-%H%M)
SSH_OPTS="-p 14422"
SRC="zabbix@200.114.104.43"          # host origen Sitio-B (ajustar usuario/IP segun inventario)
CNF="/home/zabbix/.my.cnf.diag"     # o --user/--password segun secreto entregado
BKP="/opt/monitoring/data/bkp-pre-docker"  # en VM destino (nueva)

# Schema-only (estructura, 207 CREATE TABLE)
ssh $SSH_OPTS $SRC "mysqldump --defaults-extra-file=$CNF \
  --single-transaction --quick --no-tablespaces --no-data zabbix" \
  | gzip -c > $BKP/zabbix_Sitio-B_schema_$STAMP.sql.gz

# Config-only (datos sin 7 tablas de history/trends)
ssh $SSH_OPTS $SRC "mysqldump --defaults-extra-file=$CNF \
  --single-transaction --quick --no-tablespaces zabbix \
  --ignore-table=zabbix.history --ignore-table=zabbix.history_uint \
  --ignore-table=zabbix.history_text --ignore-table=zabbix.history_str \
  --ignore-table=zabbix.history_log --ignore-table=zabbix.trends \
  --ignore-table=zabbix.trends_uint" \
  | gzip -c > $BKP/zabbix_Sitio-B_config_$STAMP.sql.gz

# Gates inmediatos (no avanzar si fallan)
gzip -t $BKP/zabbix_Sitio-B_schema_$STAMP.sql.gz && echo SCHEMA_GZIP_OK
gzip -t $BKP/zabbix_Sitio-B_config_$STAMP.sql.gz && echo CFG_GZIP_OK
ls -lh $BKP/   # esperado: schema ~20-30K gz, config ~5-10M gz (10.64 GiB origen -> ~0.3% gz)
zcat $BKP/zabbix_Sitio-B_schema_$STAMP.sql.gz | grep -c "CREATE TABLE"  # -> 207
zcat $BKP/zabbix_Sitio-B_config_$STAMP.sql.gz | grep -c "^INSERT INTO" # -> ~130-150 (0 history/trends)
zcat $BKP/zabbix_Sitio-B_config_$STAMP.sql.gz | grep -c "INSERT INTO \`history" && echo FAIL || echo HISTORY_EXCLUDED_OK
```

Notas:

- Stremear con `ssh | gzip` evita staging del dump raw en /tmp (Sitio-A lab uso 1.8G gz -> 7.3G raw; Sitio-B es 10.64 GiB raw -> staging local agotaria /tmp).
- Alternativa descartada para corte: filtrar un dump unico con `grep -v ^INSERT INTO history|trends` (requiere `grep -a` por blobs de `images` y reintroduce riesgo). Corte usa dos dumps frescos con `--ignore-table` (deterministico).
- Lab dry-run previo puede usar `zcat | grep -v -E "^INSERT INTO \`(history|...)\`"` sobre un dump stremeado al lab, pero nunca en produccion.

## 2. MySQL temporal (mysql_native_password) + import

pgloader 3.6.7 no soporta `caching_sha2_password` (default MySQL 8.0). El temporal debe lanzarse con `mysql_native_password`.

```bash
cd /opt/monitoring/zbx-in-docker/docker
sudo -n docker compose up -d postgres
sudo -n docker compose ps postgres   # esperar healthy (pg_isready)

# MySQL temporal en red backend del compose
sudo -n docker run -d --name mysql-cfg --network zbx-in-docker_backend \
  -e MYSQL_ROOT_PASSWORD=cfg-tmp -e MYSQL_DATABASE=zabbix \
  mysql:8.0 --default-authentication-plugin=mysql_native_password

# Import schema + config (orden importa: schema primero)
zcat $BKP/zabbix_Sitio-B_schema_$STAMP.sql.gz | \
  sudo -n docker exec -i mysql-cfg mysql -uroot -pcfg-tmp zabbix
zcat $BKP/zabbix_Sitio-B_config_$STAMP.sql.gz | \
  sudo -n docker exec -i mysql-cfg mysql -uroot -pcfg-tmp --force zabbix

# Validacion MySQL temporal
sudo -n docker exec mysql-cfg mysql -uroot -pcfg-tmp -e \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema='zabbix';"
# -> 207
sudo -n docker exec mysql-cfg mysql -uroot -pcfg-tmp -e \
  "SELECT status, flags, count(*) FROM zabbix.hosts GROUP BY status, flags;"
# -> 32 (status=0 flags=0), 349 (status=3), 47 (status=0 flags=2), resto disabled
```

## 3. pgloader MySQL -> Postgres

Load file generado en ventana (passwords fuera del repo). Ver `docker/pgloader.load` como plantilla lab.

```ini
LOAD DATABASE
  FROM mysql://root:cfg-tmp@mysql-cfg/zabbix
  INTO postgresql://zabbix:<POSTGRES_PASSWORD>@postgres/zabbix
WITH include drop, create tables, create indexes, reset sequences,
     workers = 4, concurrency = 2,
     multiple readers per thread, rows per range = 50000
CAST type datetime to timestamptz drop default drop not null using zero-dates-to-null
CAST type bigint to bigint drop default drop not null
CAST type tinyint to boolean drop default drop not null
ALTER SCHEMA 'zabbix' RENAME TO 'public'
;
```

Ejecucion:

```bash
# pgloader-Sitio-B.load se genera en ventana (no trackeado)
sudo -n docker run --rm --network zbx-in-docker_backend \
  -v $PWD/pgloader-Sitio-B.load:/pgloader.load:ro \
  dimitri/pgloader:latest pgloader /pgloader.load
# OK esperado: ~437k rows, 207 tablas, 521 indices, 14-20s, 0 errores
# Unico error aceptado: FK c_sysmaps_elements_2 (iconid -> images vacia en origen) — no bloqueante
# Cualquier otro ERROR => Rollback
# FIX dry-run 2026-09-19: renombrar indices idx_* antes de arrancar server (ver runbook §3).
# pgloader nombra idx_<id>_<orig> y rompe patch 07010015 `drop index proxy_history_1`.
# Ejecutar bloque rename de `docs/runbook-migracion-Sitio-B.md` §3 y verificar 0 idx_*.

sudo -n docker rm -f mysql-cfg
```

CAST y FK (ver `specs/pgloader-migration`):

- `datetime -> timestamptz using zero-dates-to-null` evita `invalid input syntax for type timestamp` por `0000-00-00 00:00:00`.
- `bigint unsigned` preservado (IDs Zabbix < 2^63-1, sin overflow).
- `tinyint(1) -> boolean` para flags/status.
- `c_sysmaps_elements_2` falla si `images` vacia: WARNING documentado, no bloquea. Post-migracion opcional: `ALTER TABLE sysmaps_elements DROP CONSTRAINT c_sysmaps_elements_2` si aplica.
- `ALTER SCHEMA 'zabbix' RENAME TO 'public'` requerido (pgloader crea schema zabbix).

## 4. Auto-migracion 7.0.29 -> 7.4.13 (7000000 -> 7040011; imagen 7.4.13 rev 3c95000 reporta mandatory 7040000 optional 7040011; docs previos decian 7040013)

Zabbix server 7.4.13 migra automaticamente el esquema al primer start. No usar upgrade manual tarball.

```bash
sudo -n docker compose up -d
sleep 60   # esperar auto-migracion
sudo -n docker logs zabbix-server 2>&1 | grep -i "upgrade\|database\|70400"
# esperado: upgrade steps 7000000 -> 7040011 (imagen 7.4.13 rev 3c95000 reporta mandatory 7040000 optional 7040011; docs previos decian 7040013), sin ERROR salvo FK conocido
sudo -n docker logs zabbix-server 2>&1 | grep -ci "error" || echo LOG_OK
# -> 0 (o 1 por FK c_sysmaps_elements_2)

# Version API
curl -s http://127.0.0.1:8080/api_jsonrpc.php -H 'Content-Type: application/json-rpc' \
  -d '{"jsonrpc":"2.0","method":"apiinfo.version","params":{},"id":1}'
# -> {"result":"7.4.13"}

# DB version
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc "SELECT mandatory FROM dbversion;"
# -> 7040011 (aceptar 7040011 o 7040013)
```

Validar `information_schema.columns column_default` vs `database/postgresql/schema.sql` del tarball 7.4.13 si hay sospecha de DEFAULT perdidos (Sitio-A detecto 63 columnas con DEFAULT caido por pgloader).

## 5. Gates de conteo post-migracion (Sitio-B)

Ejecutar via psql o API `host.get`/`item.get`/`trigger.get` tras `docker compose up -d`:

```sql
-- tablas
SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';
-- -> 207

-- hosts (comparar contra fresh dump del día; corte 2026-09-28: 26 habilitados
-- por bajas del equipo, baseline previo 32)
SELECT count(*) FROM hosts WHERE status=0 AND flags=0;
SELECT count(*) FROM hosts;
SELECT count(*) FROM hosts WHERE status=3;                -- -> 349 templates
SELECT count(*) FROM hosts WHERE status=0 AND flags=2;    -- -> 47 discovery

-- items / triggers (corte 2026-09-28: 24125 / 9878; baseline previo 26529/11086)
SELECT count(*) FROM items;
SELECT count(*) FROM triggers;

-- history/trends vacios (config-only)
SELECT count(*) FROM history;       -- -> 0
SELECT count(*) FROM history_uint;  -- -> 0
SELECT count(*) FROM trends;        -- -> 0
```

Si cualquier conteo diverge sin explicacion documentada (drift legitimo por altas/bajas del equipo) => Rollback y comparar contra fresh dump antes de reintentar.

## 6. Dry-run lab (gate obligatorio pre-corte)

Antes de cortar en produccion, stremear dumps frescos de Sitio-B al lab y ejecutar pipeline completo (MySQL temporal -> pgloader -> zabbix-server:7.4.13) capturando logs y conteos. Gate: 0 errores pgloader (salvo FK conocido), 207 tablas, conteos Sitio-B OK, API 7.4.13, sin `temporarily disabling`. Ver `docs/runbook-migracion-Sitio-B.md` Fase 1. Corte real 2026-09-28: 26 hosts / 24125 items / 9878 triggers (drift desde 32/26529/11086 por bajas del equipo), `dbversion` 7040000/7040011.

## 7. Referencias

- Metodo Sitio-A lab: `docs/migracion-Sitio-A-config-only.md` (filtrado 33s, pgloader 14.5s, 207 tablas, 521 indices).
- Runbook Sitio-A: `docs/runbook-migracion-Sitio-A.md` (dos dumps, MySQL temporal, pgloader-Sitio-A.load).
- Compose: `docker/docker-compose.yml` (DATA_DIR=/opt/monitoring/data, healthchecks).
- Checklist: `docs/migracion-checklist.md` (gates Queue, name_upper, compose config).
