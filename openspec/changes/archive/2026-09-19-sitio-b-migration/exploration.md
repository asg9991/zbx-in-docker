# Exploration: Sitio-B Zabbix Native (7.0.29 / MySQL) -> zbx-in-docker 7.4.13 / Postgres 15 (New VM)

## Current State

**Source (Sitio-B) — verified 2026-09-18 via SSH, native stack still running:**
- Ubuntu 24.04.4 LTS, 4 vCPU Xeon Silver 4208, 15 GiB RAM + 4 GiB swap.
- Disks: sda 50G (`/` LV 24G, 63% used) + sdb 200G (`/var/lib/mysql`, 13% used 24G).
- DB size 10.64 GiB total: `history_uint` 7.17 GiB, `trends_uint` 1.89 GiB, `history` 1 GiB; HK `hk_history 31d / hk_trends 365d`.
- `CacheSize 1G`, `innodb_buffer_pool 128M` (misconfigured, urgency flag for Sitio-B — Sitio-A had `128M` too but Sitio-A host had 62 GiB; Sitio-B smaller).
- Zabbix 7.0.29 (MySQL backend assumed 8.0.45-like per prompt — not yet confirmed on host, but Sitio-A analogue was 8.0.44), 79 hosts enabled (429 total incl. templates), 26529 items, 11086 triggers, ~46 NVPS.

**Destination (new VM) — not yet accessible:**
- Ubuntu 24.04, 16 GiB RAM, 150–200G disk (single volume implied, not split like Sitio-B sda/sdb).
- Target stack: `zbx-in-docker` @ `docker/docker-compose.yml` pinned to `7.4.13` (server pgsql `alpine-7.4.13`, web `alpine-7.4.13`, agent2 `alpine-7.4.13`, `postgres:15`).
- Networks `backend 172.28.90.0/24` (internal) / `frontend 172.28.91.0/24`; `DATA_DIR` not yet decided (Sitio-A lab uses `/home/.../data`, Sitio-A prod uses `/opt/monitoring/data`; Sitio-B runbook draft says `/opt/monitoring/data` with streamed dump to lab).
- Nginx template `docker/nginx/default.conf.template` with `SERVER_NAME` per-site (`envsubst`, no hardcoded domain), certs under `${DATA_DIR}/certs` / `${DATA_DIR}/certbot-webroot`.

**Lab repo reusable assets (proven on Sitio-A 7.4.8 -> 7.4.13):**
- `docs/migracion-Sitio-A-config-only.md`: validated **config-only** method — `grep -v ^INSERT INTO history|trends` over dump (33s, 1.8G gz -> 5.2M gz / 7.3G -> 42M uncompressed, 207 CREATE TABLE retained, 7307 -> 134 INSERTs), then MySQL temporal (`mysql:8.0 --default-authentication-plugin=mysql_native_password`) + `dimitri/pgloader` docker (~14.5s, 437k rows, 207 tables, 521 indexes). Postgres test DB 99 MB, `hosts 491 / 77 enabled / 366 templates`, `items 28633`, `triggers 11069`, zero history/trends verified.
- `docs/runbook-migracion-Sitio-A.md`: authoritative cut procedure — schema-only dump + config-only dump (`--ignore-table` for 7 history/trends tables + `--no-data` schema), stop `zabbix-server/zabbix-agent/nginx/php-fpm` (MySQL stays up as pgloader source), `docker compose up -d postgres` (wait healthy), MySQL temporal in `zbx-in-docker_backend`, pgloader file `pgloader-Sitio-A.load` with `include drop, create tables, create indexes, reset sequences, workers=4, concurrency=2, multiple readers per thread, rows per range=50000` + `CAST datetime -> timestamptz drop default drop not null using zero-dates-to-null` + `ALTER SCHEMA zabbix RENAME TO public`.
- `docker/pgloader.load`: committed lab example (zabbix-mysql-test -> zabbix-pg-test). Sitio-A prod variant documented as `pgloader-Sitio-A.load` / `pgloader_prod.load`.
- `scripts/bootstrap_lab_agent.py`: stdlib-only, API `host.get`/`host.update` via `Authorization: Bearer` (Zabbix 7.x), idempotent repoint of host `Zabbix server` interface `127.0.0.1:10050 -> dns zabbix-agent useip=0`. Validated fix for `connection refused` every clean install.
- `scripts/bootstrap_lab_sim.py`: lab-only, not reusable for Sitio-B.
- `docs/instalacion.md`: tuning profile tested on Sitio-A (123 hosts / 28k items) `ZBX_STARTPOLLERS=30 SNMPPOLLERS=25 PINGERS=20 UNREACHABLE=5 TRAPPERS=10 PREPROCESSORS=16 DBSYNCERS=8 CACHESIZE=2G VALUECACHESIZE=2G` + warning to replicate `zabbix_server.conf` values; `DATA_DIR`, env handling, network table, VPN `ip rule` gotcha (`table 220` swallowing 172.28.90/91), upgrade auto-migration note.
- `docs/migracion-checklist.md` + `docs/checklist-servicio.md` + `docs/diagnostico-Sitio-A-20250915.md`: hard-won gates — cgroup check for double `zabbix_server` (systemctl lies after manual `--foreground`), `mask` vs `disable`, race on two servers against same DB, netplan persistence, queue/preprocessing saturation, `name_upper` empty after API inserts (search break), `config_cache_reload` after inserts.

### Affected Areas
- `docker/docker-compose.yml` — pinned versions, `DATA_DIR` volume, healthcheck, network subnets; Sitio-B may need different `DATA_DIR` and possibly port/TLS overrides but no compose fork expected.
- `docker/pgloader.load` / `docker/pgloader-Sitio-A.load` pattern — must be adapted for 7.0->7.4 jump (new CAST quirks, missing constraints, 7.0 schema specifics); committed file is lab-only, prod file stays untracked with real passwords.
- `scripts/bootstrap_lab_agent.py` — reusable as-is for repointing `Zabbix server` on Sitio-B (API) or as SQL fallback `UPDATE interface SET dns='zabbix-agent', useip=0 WHERE hostid=...`.
- `docker/.env.example` + `docker/.env` (gitignored) — `POSTGRES_PASSWORD` (single source of truth, init-only), `DATA_DIR`, `SERVER_NAME`, `TZ`, tuning `ZBX_*`; Sitio-B needs its own `.env` values and tuning replica of native `zabbix_server.conf`.
- `docker/nginx/default.conf.template` — generic; Sitio-B needs `SERVER_NAME` + cert provisioning (`docs/tls-letsencrypt-direct.md` or cloudflare); no code change.
- `docs/migracion-Sitio-A-config-only.md` + `docs/runbook-migracion-Sitio-A.md` — reference, not modified in explore; gap analysis drives new `Sitio-B-*` runbook/checklist.
- `docs/migracion-checklist.md`, `docs/checklist-servicio.md` — apply directly to Sitio-B cut validation (gate thresholds differ: 79 vs 76/77 hosts, 429 total).
- New VM provisioning (outside repo) — `/opt/monitoring/zbx-in-docker`, `/opt/monitoring/data`, `/opt/monitoring/bkp-pre-docker`, sudoers, Docker 29.8.0-equivalent.

### Approaches

1. **Config-only migration (chosen for Sitio-A, required for Sitio-B) — filtered dump without history/trends**
   - Pros: dump 1.8G -> 5M gz; Postgres 99M vs ~10G; pgloader 14s vs minutes; no housekeeper/partitioning load; proven twice on Sitio-A.
   - Cons: history/trends truncated at cut; post-cut dashboards show gap (expected); need explicit customer sign-off (Sitio-A already approved this trade).
   - Effort: Low (reuse grep filter or `--ignore-table` fresh dump; two lines).

2. **Full history/trends migration**
   - Pros: no data gap; forensic continuity.
   - Cons: 10.6G MySQL -> ~7G+ Postgres plus indexes; longer dump/restore window, larger VM disk pressure (even 150G ok but slower cut), pgloader or `mysqldump|psql` would need `history*` table handling + partitioning maintenance; against explicit Sitio-B requirement.
   - Effort: High — rejected. Keep as documented alternative only.

3. **pgloader direct (mysql-cfg container -> postgres) — runbook approach**
   - Pros: handles `utf8mb4->utf8`, `bigint unsigned->bigint`, `datetime->timestamptz`, recreates indexes/FKs, `reset sequences`, no host `apt install`; 14.5s on Sitio-A; docker-only, no sudo for pgloader itself.
   - Cons: requires `mysql_native_password` (MySQL 8.0 default `caching_sha2_password` incompatible with pgloader 3.6.7); needs temporary MySQL container with filtered import (extra 21s) and shared network `zbx-in-docker_backend`.
   - Effort: Low — preferred.

4. **Dump-intermediate (pg_dump from intermediate pg-test -> psql into prod postgres)**
   - Pros: decouples MySQL lifetime from cut; allows offline validation of intermediate Postgres before touching prod; useful when VM not yet accessible (stream dump to lab).
   - Cons: extra dump/restore step, double disk usage, sequence/index recreation still via pgloader indirectly.
   - Effort: Low — keep as fallback Option B (documented in migracion-Sitio-A-config-only.md §5).

5. **API repoint (`bootstrap_lab_agent.py` via `host.update`) vs direct SQL (`UPDATE interface SET dns='zabbix-agent', useip=0`)**
   - Pros API: idempotent, auditable via auditlog, matches install docs, works from compose network; handles auth Bearer (7.x).
   - Pros SQL: works even if API down; single `psql` line, faster during cut (runbook uses SQL).
   - Cons API: needs `ZABBIX_USER/PASSWORD`, token handling, API reachable (60s wait after `up -d`).
   - Cons SQL: bypasses audit, needs `name_upper` follow-up (`SELECT ... WHERE name_upper=''`) per checklist §9; risks silent drift if schema changes.
   - Effort: Low either — recommendation: keep SQL in runbook for determinism, retain script for lab/pre-prod and as rollback-safe alternative.

6. **New VM vs in-place (Sitio-B-specific divergence from Sitio-A)**
   - Pros new VM: zero risk of double `zabbix_server` (cgroup confusion), no need to `mask`/`kill` native immediately, agents can be repointed via IP/DNS cut, rollback is DNS/IP revert not package restore, cleaner `DATA_DIR` layout, Sitio-A VPN/IPSec gotcha (`table 220`) does not apply — Sitio-B is direct SSH.
   - Cons new VM: new IP/hostname for agents (requires repoint of 79 hosts or DNS CNAME), firewall rules, `SERVER_NAME` cert issuance from scratch, need fresh MySQL `mysqldump` streamed over SSH (`mysqldump --single-transaction --quick --no-tablespaces`) rather than local file copy; VM not yet accessible blocks validation.
   - Effort: Medium — provisioning + network/firewall, but operationally safer than Sitio-A in-place.

### Recommendation

**Stay with Sitio-A-proven config-only + pgloader direct as Option A, dump-intermediate as Option B, targeting the new VM — but bump the major version gap flag to first-class risk.**

- Reuse Sitio-A's two-dump pattern (`--no-data` schema + `--ignore-table` config-only for 7 tables) rather than post-hoc `grep` filtering, because Sitio-B source is 7.0.29 and filtering a 10G dump with `grep -a` risks blob pitfalls on `images` (runbook calls out `grep -a` requirement). For lab pre-validation before VM access, still allow `zcat | grep -v ^INSERT INTO` over a streamed dump (as in Sitio-A's 33s path) — but production cut should be fresh `mysqldump --ignore-table` streamed over SSH to avoid carrying history at all.
- Keep MySQL native **up** as pgloader source during cut; stop only `zabbix-server/zabbix-agent/nginx/php-fpm` (and later `mysql` only after 1-week stability and backup verification). This preserves `--single-transaction` consistency and avoids double-write.
- For schema jump 7.0.29 -> 7.4.13, force a **pre-prod dry run in lab**: import Sitio-B filtered dump into `mysql:8.0` + pgloader `zabbix-pg-test` + start `zabbix-server:7.4.13` and capture `docker logs zabbix-server | grep -i "upgrade\|database"` for the expected chain (7000000-ish -> 7040013). The Sitio-A jump was single digits (7040009->7040013); Sitio-B traverses ~4 minor releases with potential breaking `CAST`/`DEFAULT`/`FK` deltas — validate column defaults against upstream `database/postgresql/schema.sql` as checklist §7 warns (Sitio-A found 63 columns with dropped `DEFAULT` via pgloader). Do not start prod server until lab dry run is green.
- Repoint via SQL in cut runbook (deterministic, 2-min green), keep `bootstrap_lab_agent.py` for pre-prod and as idempotent re-run if `available` stays 0. Add explicit `name_upper` check after any API host creation.
- `DATA_DIR` for Sitio-B: `/opt/monitoring/data` (prod convention from runbook) on the 150–200G volume; ensure partition is used for `postgres`, `certs`, `certbot-webroot`. Document that compose volume is `${DATA_DIR:-/opt/monitoring/data}/postgres`.
- Tuning: start from `docs/instalacion.md` Sitio-A profile (`30/25/20 ... 2G/1G/512M`) but **replicate `zabbix_server.conf` values from Sitio-B's current `CacheSize=1G` and `StartPingers`/`StartPollers` etc.** before finalizing `.env`; Sitio-B 79 hosts / 26k items / 46 NVPS suggests `StartPingers` higher than defaults but lower than Sitio-A's 400-previous (Sitio-A had 123 hosts / 28k items / 400 pingers native). Capture `/etc/zabbix/zabbix_server.conf` via SSH next session.

### Risks

- **VM new without access yet** — cannot validate disk layout, Docker version (needs 24+ / 29.8.0-like), `.env` secrets, `SERVER_NAME` DNS, firewall, agent reachability. Blocks real timing; proposal must gate on VM handover and include lab dry-run streamed over SSH as interim validation.
- **Major schema jump 7.0.29 -> 7.4.13** — larger delta than Sitio-A's 7.4.8->7.4.13. Risk: new tables/columns (`history` partitioning, `trends` defaults, `items`/`triggers` changes) cause pgloader `DEFAULT` loss, `FK c_sysmaps_elements_2` already known (images empty, 1 non-blocking error), or sequence drift requiring `setval` audit. Mitigation: lab auto-migration dry run + compare `information_schema.columns column_default` vs upstream tarball `schema.sql`.
- **Dump size and pipe reliability** — 10.64G DB over SSH `mysqldump` streaming may timeout or exhaust `/tmp` if staged locally (Sitio-A 1.8G already heavy). Need `--single-transaction --quick --no-tablespaces` + gzip on the fly, and `gzip -t` gate before pgloader.
- **Credentials and secrets** — `POSTGRES_PASSWORD` (init-only), `SERVER_NAME`, TLS `privkey.pem 600`, Telegram `{$TELEGRAM.BOT.TOKEN}` macro, MySQL `diag_tmp` user still unknown for Sitio-B. Must inventory before cut; runbook `diag_tmp` + `99-diag-tmp` sudoers pattern needs per-host re-confirmation.
- **TLS / nginx cut on new IP** — `SERVER_NAME` DNS must resolve to new VM before `certbot --webroot` succeeds; port 80/443 reachability check missing. For Sitio-B `redirect /zabbix/ -> /` note in runbook post-section may still apply depending on legacy URL expectations.
- **Agent repoint (79 hosts)** — Sitio-A kept same IP during in-place migration (agents reconnected automatically). New VM changes `ServerActive`/`Server` IP for active/passive agents. Requires coordinated agent config update or DNS CNAME; missed hosts will flap `unavailable` and flood `host availability` dashboard.
- **DATA_DIR and disk exhaustion** — Sitio-A `DATA_DIR=/opt/monitoring/data` assumption; Sitio-B new VM 150–200G single volume needs explicit mount/free check (`df -h >=50G free` gate in Sitio-A runbook may be insufficient for Sitio-B's larger 200G expectation — scale gate).
- **Innodb misconfig urgency** — source `innodb_buffer_pool 128M` on 10G DB signals possible slow queries at cut time (dumps under `--single-transaction` may lag). Capture `SHOW VARIABLES` and run dump during low NVPS window.
- **Rollback semantics differ** — Sitio-A rollback was `compose stop + systemctl start native` (packages intact). New VM rollback is keeping native alive until cut validated, then decommission — safer but requires explicit "keep native 1 week, then `systemctl mask/disable`" gate and backup retention of native dumps + fresh `pg_dump` before each tuning change.

### Ready for Proposal

No — **not yet, missing inputs that proposal must not assume.**

**Open questions for proposal (must resolve before `sdd-propose`):**

1. New VM access: SSH host/IP, sudo user, Docker version, filesystem layout (`/opt/monitoring` vs `/` LV), free space gate, confirmation that `DATA_DIR=/opt/monitoring/data` is approved (or alternative).
2. `zabbix_server.conf` snapshot from Sitio-B (`StartPingers`, `StartPollers`, `CacheSize`, `ValueCacheSize`, `Timeout`, `TrendCacheSize`, `UnreachableDelay`) to seed `ZBX_*` tuning — replicate or justify new values.
3. `SERVER_NAME` and TLS strategy for Sitio-B (public DNS? `letsencrypt direct` vs `cloudflare origin` vs HTTP-only lab phase), ports `HTTP_PORT/HTTPS_PORT`, certbot email.
4. MySQL source details: version (`SELECT VERSION()`), dump method approval (`mysqldump --single-transaction --quick --no-tablespaces` over SSH vs local file), dump destination (`/opt/monitoring/bkp-pre-docker` on new VM vs streamed to lab), retention.
5. Agent repoint plan: passive vs active agents count, whether DNS `zabbix.Sitio-B...` CNAME can absorb IP change, or IP update via GPO/script, and validation query (`SELECT host, available FROM hosts WHERE status=0`).
6. Housekeeper / partition retention: keep Sitio-A-like `31d/365d` or adjust for Postgres, and whether Timescale is ever in scope (currently no).
7. Acceptance gates: expected counts (`hosts 79/429`, `items 26529`, `triggers 11086`, `207` tables) — confirm no drift since 2026-09-18 SSH snapshot, and who signs off delta explanation.
8. Rollback decision: keep native alive how long post-cut, when to `mask`/`disable mysql`, backup offsite destination.
9. Credential handling: `POSTGRES_PASSWORD` generation, `.env` ownership, `diag_tmp` user scope for dump.

**Next recommended:** `sdd-research` (optional but advised) for 7.0->7.4 schema delta source-backed evidence, then `sdd-propose` once VM access + answers above are available. Explore artifact is persisted; no code change required at this stage.

