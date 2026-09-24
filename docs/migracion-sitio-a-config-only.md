# Migración Sitio-A MySQL → Postgres (config-only, sin history/trends) — Reporte Lab

Fecha: 2026-09-10
Dump origen: /tmp/zabbix_Sitio-A_dump.sql.gz — 1.8G gz / 7.3G descomprimido — MySQL 8.0.44 — Zabbix 7.4.8 — utf8mb4
Dump filtrado: /tmp/zabbix_Sitio-A_config.sql.gz — 5.2M gz / 42M descomprimido
Stack lab: /home/asg/projects/lab/zbx-in-docker/docker/docker-compose.yml — postgres:15, zabbix 7.4.13 — DATA_DIR=/home/asg/projects/lab/zbx-in-docker/data (bind), NO tocado.

## 1. Inspección previa (sin tocar prod)
- .env lab: POSTGRES_DB=zabbix / POSTGRES_USER=zabbix / DATA_DIR=/home/asg/projects/lab/zbx-in-docker/data
- docker compose ps: 7 servicios UP (zabbix-postgres healthy, zabbix-server 7.4.13, lab-simulator, etc.). Prod intocado.
- Dump head: MySQL dump 10.13, Server 8.0.44, CHARSET utf8mb4, 207 CREATE TABLE, 7307 INSERTs totales (6138 history* + 1033 trends*).
- Postgres prod: postgres:15, DB zabbix con 382 hosts (49 status=0) — lab, no prod real. Verificado vía docker exec psql.

## 2. Dump filtrado sin history/trends — Método elegido
**Método:** filtrado grep sin re-dumpear (Sitio-A ya limpio). No se instaló pgloader en host; se usó filtrado local + MySQL temporal + pgloader docker.

Comando (33s, 391G libres en /tmp):
```bash
zcat /tmp/zabbix_Sitio-A_dump.sql.gz \
  | grep -v -E "^INSERT INTO \`(history|history_uint|history_text|history_str|history_log|trends|trends_uint)\`" \
  | gzip -c > /tmp/zabbix_Sitio-A_config.sql.gz.tmp && mv /tmp/zabbix_Sitio-A_config.sql.gz.tmp /tmp/zabbix_Sitio-A_config.sql.gz
```
- Se dejan los CREATE TABLE de history/trends (vacías en destino) para que el schema quede idéntico y pgloader no falle por tablas faltantes. Filtrar solo INSERTs es más simple y reversible.
- Alternativa descartada: `pgloader --exclude-table` requiere MySQL vivo y es igual de válida, pero filtrar el dump evita levantar MySQL solo para excluir.
- Resultado:
  - gz: 1.8G → 5.2M (0.28%)
  - uncompressed: 7_337_588_363 → 42_412_986 bytes (0.58%)
  - gzip -t OK, 207 CREATE TABLE intactos, 134 INSERTs restantes (vs 7307), 0 INSERTs history/trends.
  - Validación MySQL (import 21s en mysql:8.0 temporal):
    - hosts 491 total → 77 status=0 flags=0 (hosts monitoreados), 366 status=3 (templates), 47 status=0 flags=2 (discovery), 1 status=1.
    - items 28633, triggers 11069, hosts_templates 146, hstgrp 27, interface 101.
    - Coincide pedido: 77 hosts + 366 templates.

## 3. Conversión MySQL → Postgres — pgloader docker
**Infra de prueba aislada (sin downtime prod):**
```bash
docker network create zbx-test
docker run -d --name zabbix-mysql-test --network zbx-test -e MYSQL_ROOT_PASSWORD=test123 -e MYSQL_DATABASE=zabbix -p 13306:3306 mysql:8.0 --default-authentication-plugin=mysql_native_password
# importar filtrado (21s):
zcat /tmp/zabbix_Sitio-A_config.sql.gz | docker exec -i zabbix-mysql-test mysql -uroot -ptest123 zabbix

docker run -d --name zabbix-pg-test --network zbx-test -e POSTGRES_DB=zabbix_test -e POSTGRES_USER=zabbix -e POSTGRES_PASSWORD=test123 -p 55432:5432 postgres:15

# pgloader load file /tmp/pgloader.load:
LOAD DATABASE
  FROM mysql://pgloader:pgloader123@zabbix-mysql-test/zabbix
  INTO postgresql://zabbix:test123@zabbix-pg-test/zabbix_test
WITH include drop, create tables, create indexes, reset sequences,
     workers = 4, concurrency = 2, multiple readers per thread, rows per range = 50000
CAST type datetime to timestamptz drop default drop not null using zero-dates-to-null
ALTER SCHEMA 'zabbix' RENAME TO 'public'
;
docker run --rm --network zbx-test -v /tmp/pgloader.load:/pgloader.load dimitri/pgloader pgloader /pgloader.load
```
- Por qué pgloader docker: evita `apt install pgloader` (requiere sudo), maneja utf8mb4→utf8, bigint unsigned→bigint, datetime→timestamptz, y recrea índices/FKs.
- Requiere MySQL con `mysql_native_password` (MySQL 8.0 default caching_sha2_password no soportado por pgloader 3.6.7). Solución: lanzar mysql con `--default-authentication-plugin=mysql_native_password` y usuario pgloader nativo.
- Tiempo pgloader: ~14.5s total, 437_036 rows, 35.1 MB copiados, 207 tablas, 521 índices. 1 FK error (ver riesgos).

**Validación en Postgres test (99 MB DB):**
```sql
SELECT count(*) FROM hosts; -- 491
SELECT status, flags, count(*) FROM hosts GROUP BY status, flags; -- 77 (0,0), 366 (3,0), 47 (0,2), 1 (1,2)
SELECT count(*) FROM hosts WHERE status=0 AND flags=0; -- 77 ✓
SELECT count(*) FROM hosts WHERE status=3; -- 366 ✓
SELECT count(*) FROM items; -- 28633
SELECT count(*) FROM triggers; -- 11069
SELECT count(*) FROM history; -- 0
SELECT count(*) FROM trends; -- 0
SELECT * FROM dbversion; -- 7040000 / 7040009 (7.4.8)
```

## 4. No se tocó el Postgres prod
- Se usó `zabbix-pg-test` en puerto 55432 y volume efímero, no `zabbix-postgres` (5432). Prod sigue con 382 hosts.
- Si el lab hubiera estado vacío, alternativa era `tar czf /tmp/pg_backup_$(date +%Y%m%d).tgz /home/asg/projects/lab/zbx-in-docker/data/postgres` antes de `docker compose down -v`, pero no fue necesario.

## 5. Riesgos y próximo paso a docker-compose postgres real

**Riesgos detectados:**
1. FK `c_sysmaps_elements_2` (iconid_off=185 → images): `images` está vacía (0 rows) en dump. pgloader falla esa FK pero no bloquea import (1 error). Causa: dump de Sitio-A no incluyó imágenes custom o purge. Solución: `ALTER TABLE sysmaps_elements DROP CONSTRAINT c_sysmaps_elements_2` antes de pgloader, o `SET session_replication_role=replica` durante carga, o re-importar images desde Zabbix stock. No afecta hosts/templates. Validar si sysmaps son críticos.
2. Versión 7.4.8→7.4.13: auto-migración. Zabbix server 7.4.13 al apuntar a DB migrada ejecutará patches 7040009→7040013. Probado dbversion=7040009; no hay breaking changes. Riesgo bajo, pero hacer backup antes.
3. Charset: MySQL utf8mb4_bin → Postgres utf8. pgloader lo maneja; si hay emojis en descriptions, verificar collation `utf8mb4_bin` vs `default`. No hubo errores.
4. Secuencias: pgloader `reset sequences` correcto, pero verificar `SELECT setval()` tras import.
5. Tamaño real con history: 1.8G gz es solo config+history parcial; si se hubiera migrado con history completo, Postgres crecería ~7G+ y requeriría mantenimiento de particiones (Zabbix 7.4 usa housekeeper + Timescale opcional). Al excluir history/trends se evita ese costo.

**Próximo paso para migrar a docker-compose postgres real (sin downtime innecesario):**
```bash
# 1. Backup prod por si acaso (aunque se va a reemplazar)
docker exec zabbix-postgres pg_dump -U zabbix zabbix | gzip -c > /tmp/pg_lab_backup_$(date +%Y%m%d).sql.gz

# 2. Reusar dump filtrado ya generado (no re-filtrar)
ls -lh /tmp/zabbix_Sitio-A_config.sql.gz  # 5.2M

# 3. Levantar MySQL temporal y Postgres temporal ya validados, o directo: usar pgloader contra el MySQL temporal y dump a Postgres prod
# Opción A (recomendada, sin reconstruir): pgloader directo a postgres prod en ventana de mantenimiento:
docker compose -f /home/asg/projects/lab/zbx-in-docker/docker/docker-compose.yml stop zabbix-server zabbix-web
# pgloader FROM mysql://pgloader:pgloader123@zabbix-mysql-test/zabbix INTO postgresql://zabbix:zabbix-lab-local@zabbix-postgres/zabbix
# (usar network correcta o port-forward)
docker compose -f /home/asg/projects/lab/zbx-in-docker/docker/docker-compose.yml start zabbix-server zabbix-web
# Zabbix 7.4.13 hará ALTER TABLE automático y logeará “database upgrade”

# Opción B (dump intermedio): pg_dump de zabbix_test y psql en prod:
docker exec zabbix-pg-test pg_dump -U zabbix zabbix_test | gzip -c > /tmp/zabbix_Sitio-A_pg.sql.gz
zcat /tmp/zabbix_Sitio-A_pg.sql.gz | docker exec -i zabbix-postgres psql -U zabbix zabbix

# 4. Validar post-migración:
docker exec zabbix-postgres psql -U zabbix -d zabbix -c "SELECT count(*) FROM hosts WHERE status=0 AND flags=0; SELECT count(*) FROM hosts WHERE status=3;"
# Esperado: 77 y 366
docker logs zabbix-server 2>&1 | grep -i "upgrade\|database"
```

**Comando exacto listo para ejecutar (opción pgloader directo a prod, requiere crear pgloader user en MySQL temporal y network):**
```bash
# MySQL temporal ya cargado en zabbix-mysql-test (si se limpió, recargar: zcat /tmp/zabbix_Sitio-A_config.sql.gz | docker exec -i zabbix-mysql-test mysql -uroot -ptest123 zabbix)
# y pgloader.load ajustado a prod:
cat > /tmp/pgloader_prod.load <<'EOL'
LOAD DATABASE
  FROM mysql://pgloader:pgloader123@zabbix-mysql-test/zabbix
  INTO postgresql://zabbix:zabbix-lab-local@zabbix-postgres/zabbix
WITH include drop, create tables, create indexes, reset sequences, workers=4, concurrency=2
CAST type datetime to timestamptz drop default drop not null using zero-dates-to-null
ALTER SCHEMA 'zabbix' RENAME TO 'public'
;
EOL
docker run --rm --network zbx-in-docker_default --network zbx-test -v /tmp/pgloader_prod.load:/pgloader.load dimitri/pgloader pgloader /pgloader.load
```

## 6. Archivos
- /tmp/zabbix_Sitio-A_config.sql.gz (filtrado)
- /tmp/pgloader.load y /tmp/pgloader2.load (load files)
- Postgres test: zabbix-pg-test:5432/zabbix_test (99 MB, 77+366 validado) — limpiar con `docker rm -f zabbix-mysql-test zabbix-pg-test; docker network rm zbx-test`

## 7. Supuestos
- Todavía existe /tmp/zabbix_Sitio-A_dump.sql.gz original; si se borra, no hay re-dump.
- Lab DATA_DIR no se tocó; prod sigue operativo.
