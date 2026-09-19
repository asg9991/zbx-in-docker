# Runbook de corte — Sitio-A: Zabbix nativo 7.4.8 (MySQL) → zbx-in-docker 7.4.13 (Postgres)

Ventana con baja total del stack nativo. Pre-staging ya completo (backup 1.8G,
Docker 29.8.0, repo en `/opt/monitoring/zbx-in-docker`, imágenes listas).
Rollback = `compose stop` + `systemctl start` nativo (paquetes intactos).

## 0. Pre-chequeos (5 min, sin corte)

```bash
df -h / | tail -n 1                                   # >= 50G libres
systemctl is-active zabbix-server zabbix-agent nginx mysql
cd /opt/monitoring/zbx-in-docker/docker && sudo -n docker compose ps
ls -lh /opt/monitoring/bkp-pre-docker/
```

## 1. Dump config-only + schema frescos (2 min, nativo sigue UP)

`--ignore-table` excluye también el CREATE: por eso se dumpea schema aparte.
`grep -a` es obligatorio si se filtra por pipe (blobs de `images`).

```bash
STAMP=$(date +%Y%m%d-%H%M)
sudo -n mysqldump --defaults-extra-file=/home/zabbix/.my.cnf.diag \
  --single-transaction --quick --no-tablespaces --no-data zabbix \
  | gzip -c > /opt/monitoring/bkp-pre-docker/zabbix_Sitio-A_schema_$STAMP.sql.gz
sudo -n mysqldump --defaults-extra-file=/home/zabbix/.my.cnf.diag \
  --single-transaction --quick --no-tablespaces zabbix \
  --ignore-table=zabbix.history --ignore-table=zabbix.history_uint \
  --ignore-table=zabbix.history_text --ignore-table=zabbix.history_str \
  --ignore-table=zabbix.history_log --ignore-table=zabbix.trends \
  --ignore-table=zabbix.trends_uint \
  | gzip -c > /opt/monitoring/bkp-pre-docker/zabbix_Sitio-A_config_$STAMP.sql.gz
gzip -t /opt/monitoring/bkp-pre-docker/zabbix_Sitio-A_config_$STAMP.sql.gz && echo CFG_OK
ls -lh /opt/monitoring/bkp-pre-docker/   # schema ~21K, config ~5-10M esperado
```

## 2. Stop nativo (corte, 1 min) — MySQL queda UP como fuente de pgloader

```bash
sudo -n systemctl stop zabbix-server zabbix-agent nginx php8.3-fpm
ss -tln | grep -E ':80 |:8080 |:10051 ' || echo PUERTOS_LIBRES
```

## 3. Postgres UP + import config via pgloader (5 min)

```bash
cd /opt/monitoring/zbx-in-docker/docker
sudo -n docker compose up -d postgres
# esperar healthy:
sudo -n docker compose ps postgres

# MySQL temporal con schema + config (red del compose):
sudo -n docker run -d --name mysql-cfg --network zbx-in-docker_backend \
  -e MYSQL_ROOT_PASSWORD=cfg-tmp -e MYSQL_DATABASE=zabbix \
  mysql:8.0 --default-authentication-plugin=mysql_native_password
zcat /opt/monitoring/bkp-pre-docker/zabbix_Sitio-A_schema_$STAMP.sql.gz | \
  sudo -n docker exec -i mysql-cfg mysql -uroot -pcfg-tmp zabbix
zcat /opt/monitoring/bkp-pre-docker/zabbix_Sitio-A_config_$STAMP.sql.gz | \
  sudo -n docker exec -i mysql-cfg mysql -uroot -pcfg-tmp --force zabbix
# validar: 207 tablas y hosts esperados (ver gates abajo)

# pgloader: mysql-cfg -> postgres (pass de docker/.env, no imprimir):
sudo -n docker run --rm --network zbx-in-docker_backend \
  -v $PWD/pgloader-Sitio-A.load:/pgloader.load:ro \
  dimitri/pgloader:latest pgloader /pgloader.load
# OK esperado: 0 errores, o 1 solo error FK c_sysmaps_elements_2 (no bloqueante,
# pre-existente: images vacía en origen). Cualquier otro error => ir a Rollback.
sudo -n docker rm -f mysql-cfg
```

`pgloader-Sitio-A.load` (se genera en ventana, passes fuera del repo):

```
LOAD DATABASE
  FROM mysql://root:cfg-tmp@mysql-cfg/zabbix
  INTO postgresql://zabbix:<POSTGRES_PASSWORD>@postgres/zabbix
WITH include drop, create tables, create indexes, reset sequences,
     workers = 4, concurrency = 2,
     multiple readers per thread, rows per range = 50000
CAST type datetime to timestamptz drop default drop not null using zero-dates-to-null
ALTER SCHEMA 'zabbix' RENAME TO 'public'
;
```

## 4. Up completo + validación (10 min)

```bash
sudo -n docker compose up -d
sleep 60   # el server auto-migra esquema 7.4.8 -> 7.4.13
curl -s http://127.0.0.1/api_jsonrpc.php -H 'Content-Type: application/json-rpc' \
  -d '{"jsonrpc":"2.0","method":"apiinfo.version","params":{},"id":1}'
# -> {"jsonrpc":"2.0","result":"7.4.13","id":1}
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';"
# -> 207 (si da 200, faltan history/trends: falló el schema, repetir paso 3)
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc \
  "SELECT count(*) FROM hosts WHERE status=0 AND flags=0;"
# -> 76 el 2026-09-14 (era 77 el 2026-09-10: drift legítimo por trabajo del
# equipo — borraron ejemplo.com e importaron templates VLAN).
# ANTES del up, comparar contra fresh dump y explicar cualquier delta;
# delta sin explicación => Rollback.
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc \
  "SELECT count(*) FROM hosts WHERE status=3;"
# -> 367 el 2026-09-14 (era 366: +Mikrotik VLAN Sitio-A/Generic by SNMP)
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1/
# -> 200
sudo -n docker logs --since 10m zabbix-server 2>&1 | grep -ci error || echo LOG_OK
```

Gates: si API != 7.4.13, tablas != 207, counts con delta sin explicar,
o frontend != 200 tras 2 intentos => **Rollback**.

## 5. Repoint agent del host "Zabbix server" (2 min)

La interfaz nativa apunta a 127.0.0.1; debe usar el agent2 del compose.

```bash
sudo -n docker exec zabbix-postgres psql -U zabbix -c \
  "UPDATE interface SET dns='zabbix-agent', useip=0 WHERE hostid=(SELECT hostid FROM hosts WHERE host='Zabbix server') AND type=1;"
# en ~2 min: SELECT available FROM hosts WHERE host='Zabbix server';  -> 1
```

## 6. Validación funcional (10 min)

- `ss -tln | grep 10051` => docker-proxy en escucha.
- Valores fluyendo: `SELECT count(*) FROM history;` dos veces con 2 min de
  diferencia => crece.
- Frontend con credenciales del nativo (tabla users migrada, sin reset).
- Agents activos reconectan solos al mismo puerto/IP (sin cambios en campo).

## Rollback (5 min)

```bash
cd /opt/monitoring/zbx-in-docker/docker && sudo -n docker compose stop
sudo -n systemctl start mysql zabbix-server zabbix-agent nginx php8.3-fpm
systemctl is-active zabbix-server nginx
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/
```

## Post (fuera de ventana)

- `systemctl disable zabbix-server zabbix-agent` (solo tras validación OK;
  rollback futuro = enable+start).
- MySQL nativo: `stop + disable` cuando se confirme estabilidad (1 semana).
- Borrar `/etc/sudoers.d/99-diag-tmp` en Sitio-A y Sitio-B + `DROP USER 'diag_tmp'`.
- Deploy key en Sitio-A/Sitio-B para pulls futuros del repo.
- Sitio-B: mismo runbook, con `DATA_DIR=/opt/monitoring/data` (dump stremeado
  al lab, no local) y redirect `/zabbix/` -> `/` en nginx del compose.

## Nota TLS (genérico, post-migración)

Este runbook conserva la historia tal cual se ejecutó en Sitio-A. El setup TLS
resultante quedó generalizado: el vhost es un template
(`docker/nginx/default.conf.template`, `SERVER_NAME` per-site) y Sitio-A es una
instanciación más. Procedimientos vigentes:

- `docs/tls-letsencrypt-direct.md` (HTTP-01 webroot, renovación + deploy-hook)
- `docs/tls-cloudflare-origin.md` (alternativa detrás del proxy naranja)
