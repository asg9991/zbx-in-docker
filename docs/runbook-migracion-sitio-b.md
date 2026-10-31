# Runbook de corte — Sitio-B: Zabbix nativo 7.0.29 (MySQL) -> zbx-in-docker 7.4.13 (Postgres) en VM nueva

Ventana: Fase 1 en `200.114.104.43:8080` HTTP sin TLS (no 14422: lo usa SSH).
Fase 2 rota a `200.114.104.38:80/443` + Cloudflare TLS.
Rollback: `docker compose stop` + `systemctl start` nativo (paquetes intactos) con MySQL siempre UP durante corte.
Metodo: dos dumps config-only stremeados por SSH :14422, MySQL temporal `mysql_native_password`, pgloader `workers=4 concurrency=2`.
Anti-susto: tras migrar a staging, apagar actions y Telegram hasta el corte.

> **Aclaracion:** Sitio-A es referencia de metodo lab-validada solamente. Este runbook se ejecuta
> exclusivamente sobre dumps frescos de Sitio-B stremeados por SSH. No se reutilizan dumps de Sitio-A.

## 0. Pre-chequeos (5 min, sin corte)

```bash
df -h /opt/monitoring/data | tail -n 1          # >= 50G libres (volumen 150-200G; lab verificado 2026-09-19: 248G LV / 250G thin via lsblk, 63% used origen)
lsblk -o NAME,SIZE,TYPE,MOUNTPOINT               # confirmar LV 248G / thin 250G en VM nueva
systemctl is-active zabbix-server zabbix-agent nginx mysql  # nativo UP
cd /opt/monitoring/zbx-in-docker/docker && sudo -n docker compose config | head -n 40
ls -lh /opt/monitoring/data/bkp-pre-docker/     # existe, escribible
cat docker/.env | grep -E "DATA_DIR|SERVER_NAME|POSTGRES_PASSWORD|ZBX_"  # provenance OK
```

Gate: `docker compose config` exit 0 sin warnings. Si falla => no iniciar ventana.

## 1b. Silenciar notificaciones en staging (anti-susto, inmediato tras `up -d`)

El staging hereda actions y mediatypes (Telegram): con hosts sin datos
dispara alertas a técnicos. Apagar antes de validar:

```bash
docker exec zabbix-postgres psql -U zabbix -d zabbix -tAc \
  "UPDATE actions SET status=1 WHERE status=0;"
docker exec zabbix-postgres psql -U zabbix -d zabbix -tAc \
  "UPDATE media_type SET status=1 WHERE status=0 AND name ILIKE '%telegram%';"
docker exec zabbix-postgres psql -U zabbix -d zabbix -tAc \
  "DELETE FROM escalations;"
# Gate: 0 alertas nuevas en 5 min:
# SELECT count(*) FROM alerts WHERE clock > EXTRACT(EPOCH FROM now()) - 300;
# En Fase 2 se reactivan (status=0) tras validar el corte.
```

## 1. Dumps frescos config-only via SSH (3 min, nativo sigue UP) — MySQL queda UP

Dos dumps (schema + config) stremeados, no filtrado local grep. Ver `docs/migracion-Sitio-B-config-only.md` §1.

```bash
STAMP=$(date +%Y%m%d-%H%M)
SSH_OPTS="-p 6022"
SRC="zabbix@200.114.104.38"  # origen Sitio-B (vieja); destino VM nueva (SSH :14422, HTTP Fase1 :8080)
CNF="/home/zabbix/.my.cnf.diag"
BKP="/opt/monitoring/data/bkp-pre-docker"

ssh $SSH_OPTS $SRC "mysqldump --defaults-extra-file=$CNF \
  --single-transaction --quick --no-tablespaces --no-data zabbix" \
  | gzip -c > $BKP/zabbix_Sitio-B_schema_$STAMP.sql.gz

ssh $SSH_OPTS $SRC "mysqldump --defaults-extra-file=$CNF \
  --single-transaction --quick --no-tablespaces zabbix \
  --ignore-table=zabbix.history --ignore-table=zabbix.history_uint \
  --ignore-table=zabbix.history_text --ignore-table=zabbix.history_str \
  --ignore-table=zabbix.history_log --ignore-table=zabbix.trends \
  --ignore-table=zabbix.trends_uint" \
  | gzip -c > $BKP/zabbix_Sitio-B_config_$STAMP.sql.gz

gzip -t $BKP/zabbix_Sitio-B_schema_$STAMP.sql.gz && echo SCHEMA_GZIP_OK
gzip -t $BKP/zabbix_Sitio-B_config_$STAMP.sql.gz && echo CFG_GZIP_OK
ls -lh $BKP/
# Gate: ambos gzip -t OK, schema ~207 CREATE TABLE, config sin history/trends
# Si gzip -t falla => repetir dumps (pipe SSH cortado), NO avanzar a pgloader
```

## 2. Stop nativo — MySQL queda UP (1 min, inicio de corte)

```bash
sudo -n systemctl stop zabbix-server zabbix-agent nginx php8.3-fpm
# MySQL queda UP como fuente de pgloader
systemctl is-active mysql && echo MYSQL_UP_OK || echo MYSQL_DOWN_FAIL
ss -tln | grep -E ':80 |:8080 |:10051 ' || echo PUERTOS_LIBRES
# nativo API :8080 debe dar connection refused
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/ || echo NATIVO_DOWN_OK
```

Gate: `mysql` active, puertos 80/8080/10051 libres. Si MySQL cae => `systemctl start mysql` y reintentar.

## 3. Postgres UP + MySQL temporal + pgloader (5-7 min)

```bash
cd /opt/monitoring/zbx-in-docker/docker
sudo -n docker compose up -d postgres
# esperar healthy
sudo -n docker compose ps postgres
until sudo -n docker inspect --format='{{.State.Health.Status}}' zabbix-postgres | grep -q healthy; do sleep 2; done
echo POSTGRES_HEALTHY

# MySQL temporal en backend network
sudo -n docker run -d --name mysql-cfg --network zbx-in-docker_backend \
  -e MYSQL_ROOT_PASSWORD=cfg-tmp -e MYSQL_DATABASE=zabbix \
  mysql:8.0 --default-authentication-plugin=mysql_native_password
sleep 10
zcat $BKP/zabbix_Sitio-B_schema_$STAMP.sql.gz | \
  sudo -n docker exec -i mysql-cfg mysql -uroot -pcfg-tmp zabbix
zcat $BKP/zabbix_Sitio-B_config_$STAMP.sql.gz | \
  sudo -n docker exec -i mysql-cfg mysql -uroot -pcfg-tmp --force zabbix

# pgloader (password de docker/.env, no imprimir)
# pgloader-Sitio-B.load debe existir (ver docs/migracion-Sitio-B-config-only.md §3)
cat pgloader-Sitio-B.load  # verificar workers=4 concurrency=2 CAST y ALTER SCHEMA public
sudo -n docker run --rm --network zbx-in-docker_backend \
  -v $PWD/pgloader-Sitio-B.load:/pgloader.load:ro \
  dimitri/pgloader:latest pgloader /pgloader.load
# OK: 0 errores, o 1 FK c_sysmaps_elements_2 (no bloqueante). Otro ERROR => Rollback §8.
# FIX dry-run 2026-09-19: renombrar indices idx_* a nombre original (si no, server falla en patch 07010015)
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc "SELECT 'ALTER INDEX \"' || indexname || '\" RENAME TO ' || substring(indexname from 'idx_[0-9]+_(.*)') || ';' FROM pg_indexes WHERE schemaname='public' AND indexname LIKE 'idx\\_%'" > /tmp/rename_idx.sql
sudo -n docker exec -i zabbix-postgres psql -U zabbix -f /tmp/rename_idx.sql || true
# verificar: debe quedar 379 indices primarios aprox, sin idx_*
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc "SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND indexname LIKE 'idx\\_%';"
# -> 0
# FIX 2026-09-28 (Fase 2, re-migración): pgloader `include drop` solo pisa
# las tablas del dump 7.0; si el volumen ya tiene una migración previa,
# quedan tablas 7.4 (ej. `settings`) y el upgrade falla en
# `patch 07030001 ... relation "settings" already exists`.
# Partir de volumen limpio SIEMPRE en re-migración, con shell DENTRO del
# contenedor (el glob `/d/*` sin comillas lo expande el host vacío y no
# borra nada):
#   compose stop; docker run --rm -v ${DATA_DIR}/postgres:/d postgres:15 \
#     sh -c 'rm -rf /d/*'; <verificar con> ls -A <vacío>; up -d postgres.
# Los PK `idx_*_primary` colisionan con la palabra reservada: renombrarlos
# a `<tabla>_pkey` (únicos, convención PG).
# Tras re-migrar, rehacer rename-idx, DEFAULTs, repoint y anti-susto
# (todo vuelve a estado del dump).
# FIX 2026-09-28: el CAST con `drop default` deja columnas sin DEFAULT y
# rompe futuros `item.create`/`trigger.create` por API ("SQL statement
# execution has failed"). Restaurar comparando contra un prod sano:
# items.params/description/query_fields/posts/headers DEFAULT '',
# triggers.comments DEFAULT ''. Sin esto no se pueden crear ítems/triggers.
# Tras crear ítems por API, si el server dice "cannot retrieve key from
# configuration cache": `zabbix_server -R config_cache_reload`, y si
# persiste, `compose restart zabbix-server`.
sudo -n docker rm -f mysql-cfg
```

`pgloader-Sitio-B.load` (generado en ventana, fuera del repo):

```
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

## 4. Up completo + auto-migracion + gates (10 min)

```bash
sudo -n docker compose up -d
sleep 60   # auto-migracion 7000000 -> 7040011 (imagen 7.4.13 rev 3c95000 reporta mandatory 7040000 optional 7040011; docs previos decian 7040013)

# API 7.4.13
curl -s http://127.0.0.1:8080/api_jsonrpc.php -H 'Content-Type: application/json-rpc' \
  -d '{"jsonrpc":"2.0","method":"apiinfo.version","params":{},"id":1}'
# -> {"result":"7.4.13"}
# Gate: version == 7.4.13, si no => Rollback

# Frontend HTTP 200 Fase 1
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/
# -> 200

# Tablas
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';"
# -> 207

# Conteos Sitio-B
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc "SELECT count(*) FROM hosts WHERE status=0 AND flags=0;"
# -> 32
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc "SELECT count(*) FROM hosts WHERE status=3;"
# -> 349
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc "SELECT count(*) FROM items;"
# -> 26529
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc "SELECT count(*) FROM triggers;"
# -> 11086
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc "SELECT count(*) FROM hosts WHERE status=0 AND flags=2;"
# -> 47

# DB version
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc "SELECT mandatory FROM dbversion;"
# -> 7040011 (aceptar 7040011 o 7040013)

# Logs sin ERROR (salvo FK conocido)
sudo -n docker logs --since 10m zabbix-server 2>&1 | grep -ci "error" || echo LOG_OK
# Gate: 0 o 1 (FK c_sysmaps_elements_2). Mas => investigar antes de repoint.
```

Gates Fase 1 (si cualquiera falla tras 2 intentos => **Rollback §8**):

- API `apiinfo.version` == 7.4.13
- Frontend `http://127.0.0.1:8080/` == 301 a HTTPS (200 en :443)
- Tablas == 207, hosts 32/429, templates 349, items 26529, triggers 11086, discovery 47
- DB version == 7040011 (aceptar 7040011 o 7040013), logs sin ERROR

## 5. Repoint agent del host "Zabbix server" (2 min)

Interfaz nativa apunta a 127.0.0.1; debe usar `zabbix-agent` del compose (passive).

```bash
sudo -n docker exec zabbix-postgres psql -U zabbix -c \
  "UPDATE interface SET dns='zabbix-agent', useip=0 WHERE hostid=(SELECT hostid FROM hosts WHERE host='Zabbix server') AND type=1;"
# en ~2 min:
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc \
  "SELECT host, available FROM hosts WHERE host='Zabbix server';"
# -> Zabbix server | 1
sudo -n docker logs --since 5m zabbix-server 2>&1 | grep -c "temporarily disabling" || echo NO_DISABLE_OK
# Gate: available=1 en <2 min, sin temporarily disabling. Si 0 => fallback API:
# python3 scripts/bootstrap_lab_agent.py  (idempotente, Bearer auth)
```

Tambien verificar `name_upper` tras cualquier alta por API (checklist §9):

```sql
SELECT host FROM hosts WHERE name_upper='';
```

Si no vacio => `UPDATE hosts SET name_upper=upper(name) WHERE name_upper='';`

## 6. Validacion funcional Fase 1 (10 min)

- `ss -tln | grep 10051` => docker-proxy en escucha.
- History creciendo: `SELECT count(*) FROM history;` dos veces con 2 min de diferencia => crece.
- `Administration -> Queue`: 0 items delayed >30s, sin `temporarily disabling`, preprocessing ok.
- Login frontend con credenciales migradas (tabla users intacta).
- Agents pasivos/activos del mismo segmento reconectan al mismo puerto/IP (Fase 1 conserva .43).

## 7. Fase 2 — TLS en origen + Cloudflare (decidido 2026-09-29: opción A)

> **Decisión:** nube gris (DNS directo a `.38`) + Let's Encrypt en origen
> (`docs/tls-letsencrypt-direct.md`, webroot ya montado). Motivo: con plan
> Free no se puede fijar modo Full y el Flexible deja CF→origen en HTTP
> plano (credenciales en claro). Ventana ~15 min, reversible.
>
> **En evaluación con el cliente (2026-09-29): acceso solo por VPN, sin
> pública expuesta.** Implicancias a definir: agents remotos por internet
> (ej. el que llega de `.62`) necesitarían VPN o proxy; usuarios solo por
> túnel; puertos 80/443/10051 cerrados al exterior. Si se aprueba, el
> BIND pasa a las privadas y se documenta el acceso (WireGuard/IPSec,
> quién emite cuentas). Sin definición, rige opción A.

> **TLS interino (actualizado 2026-10-31):** el plan Free sigue en modo
> **Flexible**, así que Cloudflare habla al origen por HTTP:80 y el 80 debe
> seguir publicado. El origen quedó con `docker-compose.cf-flexible.yml`
> (solo en el host, fija el BIND a `.38`) montando el ejemplo estático
> `nginx/examples/https-cf-origin.conf.example`: el 443 sirve el **Origin
> certificate** de Cloudflare y ambos puertos (80 y 443) están restringidos
> por `allow`/`deny` a los rangos oficiales de Cloudflare, así que un pedido
> directo al origen devuelve 403 y el WAF no se puede saltear. En Fase2:
> pasar SSL a Full/Strict, despublicar el 80, borrar el override y `up -d`.
> El 521 inicial era el puerto 80 cerrado, no red ni MACs.

> **Resultado ventana 2026-09-28:** corte completo en una sola ventana (privadas
> + pública). El panel mueve la `.38` a nivel red (ARP gratuito no alcanza por
> filtro MAC/puerto). `ens19` lleva `.38` (+`.43` transitoria), `ens18` `.113`
> estática, `ens20` `10.0.0.37` + ruta `10.0.0.36/24 via .60`. El viejo NO se
> apaga: suelta `.38`, queda con `.116` de gestión, servicios stop. Acceso por
> salto `nueva -> vieja (.116:6022)`. Agents `available=0` en gris es estado
> estable también en el viejo (checks activos), no regresión: comparar contra
> viejo antes de alarmarse.

Pre-condicion: Fase 1 estable, Queue limpia, 79 agents con `available=1` observados al menos 30 min.

```bash
# 1. Bajar TTL DNS antes de rotar (gestion Sitio-B/Cloudflare)
# 2. Cambiar .env: HTTP_BIND_IP=200.114.104.38 HTTP_PORT=80 HTTPS_PORT=443
#    SERVER_NAME=ejemplo.com (corte 2026-09-28, resuelve a .38 via Cloudflare)
# 3. Firewall: permitir 80/443 en .38 (verificar con ss/nc desde externo)
sudo -n docker compose config | grep -A2 HTTP_BIND_IP
sudo -n docker compose up -d nginx
curl -s -o /dev/null -w '%{http_code}\n' http://200.114.104.38/
# -> 200
# TLS (Cloudflare Origin CA): cert en ${DATA_DIR}/certs, nginx 443
# Nota Fase 1: nginx exige fullchain.pem aunque sea HTTP: generar self-signed
# temporal (`openssl req -x509 -days 90 -subj "/CN=<IP-FASE1>"`) con
# `privkey.pem 600`. Si `data/certs` quedó root-owned (lo crea docker),
# `chown -R <user>:<user> data/certs` antes de generar.
curl -ks -o /dev/null -w '%{http_code}\n' https://zabbix.Sitio-B/
# -> 200 con cert valido (verificar con openssl s_client -connect zabbix.Sitio-B:443 -servername zabbix.Sitio-B)
# Redirect 80 -> 443
curl -s -o /dev/null -w '%{http_code}\n' http://zabbix.Sitio-B/
# -> 301/302 a https

# Validacion 79 agents tras rotacion
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc \
  "SELECT count(*) FROM hosts WHERE status=0 AND available=1;"
# -> 79 (o 32 si solo se cuentan habilitados sin templates/discovery — ver checklist: 32 enabled, 79 monitoreados totales con activos)
# Estricto:
sudo -n docker exec zabbix-postgres psql -U zabbix -tAc \
  "SELECT host, available FROM hosts WHERE status=0 ORDER BY host;" | grep -v " 1$"
# -> vacio (todos 1)
```

Gate Fase 2: todos los 79 agents `available=1` dentro de ventana TTL DNS. Si hay flapping => verificar firewall 10050/10051 y `Server=200.114.104.38` en agents.

## 8. Rollback

### Durante corte (antes de validar Fase 1)

```bash
cd /opt/monitoring/zbx-in-docker/docker && sudo -n docker compose stop
sudo -n systemctl start mysql zabbix-server zabbix-agent nginx php8.3-fpm
systemctl is-active zabbix-server nginx
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/
# -> 200 en <5 min, 79 agents available
```

### Post-corte (dentro de 1 semana, nativo enmascarado pero paquetes intactos)

```bash
# Revertir DNS/IP .38 -> nativo, des-enmascarar
sudo -n systemctl unmask zabbix-server zabbix-agent nginx mysql
sudo -n systemctl start mysql zabbix-server zabbix-agent nginx php8.3-fpm
# Restaurar dump fresco si hubo divergencia: zcat $BKP/zabbix_Sitio-B_config_$STAMP.sql.gz | mysql ...
# Postgres recovery si aplica: pg_dump previo en $BKP/pg_lab_*.sql.gz
```

Tras 1 semana estable: `sudo systemctl mask zabbix-server zabbix-agent nginx mysql` y decommission VM vieja. Antes, `pg_dump -U zabbix zabbix | gzip -c > $BKP/pg_Sitio-B_$(date +%Y%m%d).sql.gz` y retener 7 dias.

## 9. Post (fuera de ventana)

- `systemctl disable zabbix-server zabbix-agent` solo tras validacion OK.
- MySQL nativo `stop + disable` solo tras 1 semana de estabilidad.
- `diag_tmp` scope removal (Sitio-B): el usuario `diag_tmp` / `/etc/sudoers.d/99-diag-tmp` en Sitio-B
  es temporal solo para `mysqldump --defaults-extra-file=/home/zabbix/.my.cnf.diag` durante
  el corte. Alcance confirmado: lectura `zabbix` DB + `SHOW VARIABLES`; sin escritura.
  Tras validar Fase 1/2 estable, ejecutar `DROP USER 'diag_tmp'@'%'` y
  `sudo rm /etc/sudoers.d/99-diag-tmp` en el host origen. No reutilizar credencial
  de Sitio-A; rotar `POSTGRES_PASSWORD` en `docker/.env` si fue expuesta en logs
  (`grep -r POSTGRES_PASSWORD docker/.env` debe mostrar solo placeholder en repo).
- Deploy key repo para pulls futuros.
- Tuning `ZBX_*` ya en `docker/.env` con provenance `# Source: zabbix_server.conf` (CacheSize=1G, StartSNMPPollers=5, Timeout=4, etc.) — no tocar sin medir Queue.
- Verificacion final limpieza: `grep -R "CAMBIAR\|X.X.X.X" docker/.env` solo en `.env.example`; `docker/.env` gitignored con password real rotada post-corte.

## 10. Referencias

- `docs/migracion-Sitio-B-config-only.md` — pipeline dos dumps, pgloader, auto-migracion, conteos.
- `docs/migracion-checklist.md` — gates Sitio-B (429/349/26529/11086/47/207, Queue, name_upper, compose config, dry-run).
- `docs/migracion-Sitio-A-config-only.md` / `docs/runbook-migracion-Sitio-A.md` — metodo de referencia lab (no ejecutar sobre Sitio-A en Sitio-B).
- `docs/tls-letsencrypt-direct.md` / `docs/tls-cloudflare-origin.md` — procedimientos TLS vigentes.
