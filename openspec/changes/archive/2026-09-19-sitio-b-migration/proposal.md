# Proposal: Sitio-B Zabbix Native (7.0.29/MySQL) → zbx-in-docker (7.4.13/Postgres15) on New VM

## Intent

Migrate Sitio-B's native Zabbix 7.0.29 on MySQL 8.0.45 (10.64 GiB DB, 79 monitored hosts, 26,529 items, ~46 NVPS) to the zbx-in-docker stack (7.4.13 / Postgres 15) on a new VM (200.114.104.43:14422). Config-only migration (no history/trends) using Sitio-A's proven two-dump + pgloader pattern. Phase 1: HTTP on new IP without TLS. Phase 2: IP rotation 43→38 + Cloudflare TLS to avoid repointing 79 agents.

## Scope

### In Scope
- Config-only schema + data migration (207 tables, 32 hosts, 349 templates, 47 discovery, 26,529 items, 11,086 triggers)
- New VM provisioning validation (Docker 24+, `/opt/monitoring/data` on 150–200G volume)
- Two-dump streamed over SSH: `--no-data` schema + `--ignore-table` for 7 history/trends tables
- MySQL temporal (`mysql:8.0 --default-authentication-plugin=mysql_native_password`) + `dimitri/pgloader` (workers=4, concurrency=2, CAST datetime→timestamptz)
- Major version auto-migration 7.0.29→7.4.13 validation via lab dry-run before cut
- Zabbix server host repoint via SQL `UPDATE interface SET dns='zabbix-agent', useip=0`
- Tuning replication: `CacheSize=1G`, `StartSNMPPollers=5`, `Timeout=4` from source `zabbix_server.conf`
- Rollback: keep OLD native UP 1 week post-cut, then `systemctl mask/disable`

### Out of Scope
- Full history/trends migration (10.6 GiB excluded by design)
- TLS in Phase 1 (HTTP only on 200.114.104.43)
- Private IP / VPN setup (future Fase 3)
- Agent repoint automation (Phase 2 handles via IP rotation)
- `diag_tmp` user cleanup (already done per Sitio-A)

## Capabilities

### New Capabilities
- `Sitio-B-migration-config-only`: Config-only migration pipeline for Sitio-B (schema + data, no history/trends)
- `Sitio-B-cut-runbook`: Phase 1/2 cut procedure with IP rotation and validation gates
- `Sitio-B-tuning-replication`: ZBX_* tuning derived from source `zabbix_server.conf`

### Modified Capabilities
- `zabbix-docker-stack`: Version pin updated to 7.4.13, `DATA_DIR=/opt/monitoring/data`, new VM network binding
- `pgloader-migration`: Adapted for 7.0→7.4 major jump (CAST fallbacks, sequence reset, FK handling)

## Approach

Reuse Sitio-A's validated config-only method with these Sitio-B-specific adaptations:
1. **Pre-cut lab dry-run**: Stream fresh dumps over SSH → MySQL temporal → pgloader → start 7.4.13 server → capture auto-migration logs (7000000→7040013). Gate: zero errors except known `c_sysmaps_elements_2` FK.
2. **Cut window**: Stop native `zabbix-server/agent/nginx/php-fpm` (MySQL stays UP). `docker compose up -d postgres` → import schema+config dumps → pgloader → `docker compose up -d` → 60s auto-migration → API gate (7.4.13) + counts gate (207 tables, 32 hosts, 349 templates, 26,529 items, 11,086 triggers).
3. **Repoint**: SQL `UPDATE interface` for Zabbix server host → agent available in ~2 min.
4. **Phase 2**: Coordinate DNS/IP rotation 43→38 + Cloudflare TLS. Agents keep `Server=200.114.104.38`.

## Affected Areas

| Area | Impact | Description |
|------|--------|-------------|
| `docker/docker-compose.yml` | Modified | Pin 7.4.13, `DATA_DIR=/opt/monitoring/data`, port 14422 binding |
| `docker/pgloader.load` | Modified | Adapt for 7.0→7.4 schema (CAST, FK, defaults) |
| `docker/.env` (gitignored) | New | `POSTGRES_PASSWORD`, `SERVER_NAME`, `DATA_DIR`, `ZBX_*` tuning from source |
| `docker/nginx/default.conf.template` | Reused | `SERVER_NAME` + certs under `${DATA_DIR}/certs` |
| `scripts/bootstrap_lab_agent.py` | Reused | Idempotent repoint fallback (API) |
| `docs/migracion-Sitio-B-config-only.md` | New | Sitio-B-specific config-only guide (derived from Sitio-A) |
| `docs/runbook-migracion-Sitio-B.md` | New | Phase 1/2 cut runbook with gates |
| `docs/migracion-checklist.md` | Reused | Apply gates with Sitio-B counts |

## Risks

| Risk | Likelihood | Mitigation |
|------|------------|------------|
| Major schema jump 7.0.29→7.4.13 breaks pgloader/auto-migration | High | Lab dry-run mandatory; compare `information_schema.columns` vs upstream `schema.sql` |
| 10.6 GiB dump pipe over SSH times out / exhausts `/tmp` | Medium | `--single-transaction --quick --no-tablespaces` + gzip on-the-fly; `gzip -t` gate |
| IP rotation 43→38 coordination fails, agents flap | Medium | Phase 2 only after Phase 1 stable; DNS TTL lowering; validation query `SELECT host, available FROM hosts WHERE status=0` |
| TLS cert issuance fails on new IP (port 80/443 blocked) | Medium | Pre-check reachability; fallback HTTP-only Phase 1 |
| Source `innodb_buffer_pool=128M` causes slow dump | Low | Dump during low NVPS window; monitor `SHOW VARIABLES` |
| `POSTGRES_PASSWORD` rotation on existing volume | Low | Document: change via `ALTER USER` then sync `.env` |

## Rollback Plan

1. **During cut (before validation)**: `docker compose stop` → `systemctl start zabbix-server zabbix-agent nginx php8.3-fpm mysql` → verify native API on :8080
2. **Post-cut (within 1 week)**: Keep native services masked but packages intact. Revert DNS/IP to 38. Restore from native dump + fresh `pg_dump` if needed.
3. **After 1 week stable**: `systemctl mask zabbix-server zabbix-agent nginx mysql` → decommission old VM.

## Dependencies

- New VM accessible (SSH 200.114.104.43:14422, sudo, Docker 24+, 150–200G free)
- `zabbix_server.conf` snapshot from source (StartPingers, CacheSize, ValueCacheSize, Timeout, etc.)
- `SERVER_NAME` DNS + TLS strategy (Let's Encrypt vs Cloudflare)
- Agent repoint plan (passive vs active counts, DNS CNAME vs IP update)

## Success Criteria

- [ ] Lab dry-run: pgloader 0 errors (except known FK), 7.4.13 auto-migration logs clean, counts match (207 tables, 32 hosts, 349 templates, 26,529 items, 11,086 triggers)
- [ ] Cut: API returns 7.4.13, frontend HTTP 200, Zabbix server host agent available=1 within 2 min
- [ ] Post-cut: `Administration → Queue` clean, history growing, no `temporarily disabling`
- [ ] Phase 2: IP rotation complete, Cloudflare TLS active, all 79 agents reporting
- [ ] Rollback tested: native stack returns to service in <5 min during dry-run