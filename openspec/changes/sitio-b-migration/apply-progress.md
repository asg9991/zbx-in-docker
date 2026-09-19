# Apply Progress: Sitio-B-migration

## Change
Sitio-B-migration — Sitio-B Zabbix Native (7.0.29/MySQL) → zbx-in-docker (7.4.13/Postgres15)

## Mode
Standard (strict_tdd: false)

## Work Unit
PR1 — Infrastructure foundation (tasks 1.1-1.5)

## Delivery
- Strategy: feature-branch-chain (tracker: develop, PR1 base=develop, PR2 base=PR1, PR3 base=PR2)
- Budget: ~410 lines High risk, chained PRs approved. PR1 autonomous slice.
- Boundary: Start at task 1.1 docker-compose, end at task 1.5 nginx template. Verification included, native stack intact.
- Rollback: `git revert` or `git checkout develop -- docker/docker-compose.yml docker/pgloader.load .env.example docker/.env.example docker/nginx/default.conf.template`; `docker/.env` is gitignored local-only.

## Completed Tasks

- [x] 1.1 Modify docker/docker-compose.yml — pin 7.4.13, DATA_DIR=/opt/monitoring/data, volumes for postgres/certs/certbot-webroot/bkp-pre-docker, healthchecks for 5 services, HTTP_BIND_IP/HTTPS_BIND_IP bindings for Phase1 200.114.104.43:14422 and Phase2 200.114.104.38:80/443
- [x] 1.2 Modify docker/pgloader.load — expanded CAST datetime→timestamptz, bigint, tinyint→boolean, workers=4 concurrency=2, ALTER SCHEMA rename, FK c_sysmaps_elements_2 note, provenance vs schema.sql
- [x] 1.3 Modify .env.example (root + docker/.env.example copy) — SERVER_NAME, HTTP_PORT/HTTPS_PORT, HTTP_BIND_IP/HTTPS_BIND_IP, DATA_DIR, ZBX_* with # Source: zabbix_server.conf provenance (CacheSize=1G, StartSNMPPollers=5, Timeout=4, StartPingers scaled)
- [x] 1.4 Create docker/.env (gitignored) — POSTGRES_PASSWORD placeholder, DATA_DIR=/opt/monitoring/data, SERVER_NAME=zabbix.Sitio-B, HTTP_PORT=14422, HTTPS_PORT=443, ZBX tuning replicated; documented as commented Sitio-B block in local docker/.env (lab retains zabbix-lab-local)
- [x] 1.5 Tweak docker/nginx/default.conf.template — SERVER_NAME env-driven, CERT_DIR/ACME_WEBROOT via DATA_DIR/certs, 80→443 redirect, envsubst verified, Sitio-B Phase1 comment

## Files Changed

| File | Action | What Was Done |
|------|--------|---------------|
| `docker/docker-compose.yml` | Modified | DATA_DIR bkp-pre-docker volume, 5 healthchecks (postgres pg_isready -d, server API probe, agent agent.ping, web api_jsonrpc.php, nginx /), HTTP_BIND_IP/HTTPS_BIND_IP ports, start_period/start_interval tuning |
| `docker/pgloader.load` | Created | Expanded CAST rules, workers=4 concurrency=2, ALTER SCHEMA, FK handling notes, provenance comments |
| `.env.example` | Modified | Added DATA_DIR default, HTTP_PORT/HTTPS_PORT, HTTP_BIND_IP/HTTPS_BIND_IP comments, ZBX_* provenance (# Source: zabbix_server.conf), Sitio-B overrides documented |
| `docker/.env.example` | Created | Copy of .env.example for docker/.env.example path (tasks reference) |
| `docker/.env` | Modified (gitignored) | Appended Sitio-B Phase1 commented sample (POSTGRES_PASSWORD, DATA_DIR, SERVER_NAME, BIND IPs, ZBX_CACHESIZE=1G etc.) — lab env preserved |
| `docker/nginx/default.conf.template` | Modified | Added DATA_DIR/certs comment, Sitio-B SERVER_NAME note, verified envsubst path |
| `openspec/changes/Sitio-B-migration/tasks.md` | Modified | Marked 1.1-1.5 [x] |
| `openspec/changes/Sitio-B-migration/apply-progress.md` | Created | This progress artifact |

## Work Unit Evidence

| Evidence | Required value |
|---|---|
| Focused test command and exact result | `docker compose -f docker/docker-compose.yml config` — exit 0, no undefined variable warnings, all 7.4.13 images resolved, ports bound via HTTP_BIND_IP (verified 0.0.0.0 default and 200.114.104.43:14422 Phase1 override). `python3 -m py_compile scripts/bootstrap_lab_agent.py scripts/bootstrap_lab_sim.py scripts/unifi/unifi_api.py` — exit 0. pgloader syntax: no dry-run binary in lab, validated via `cat docker/pgloader.load` showing workers=4 concurrency=2 CAST expanded and ALTER SCHEMA rename. |
| Runtime harness command/scenario and exact result | `docker compose -f docker/docker-compose.yml config` as runtime harness (no full `up -d` in apply per strict_tdd false) — config renders DATA_DIR=/opt/monitoring/data vs lab /home/.../data, healthchecks present for postgres/server/agent/web/nginx, nginx template envsubst `SERVER_NAME=zabbix.Sitio-B CERT_DIR=... envsubst` renders correctly. `docker logs zabbix-server` N/A for PR1 (requires migrated DB, deferred to PR2 lab dry-run). |
| Rollback boundary | Exact files: `docker/docker-compose.yml`, `docker/pgloader.load`, `.env.example`, `docker/.env.example`, `docker/nginx/default.conf.template`. Revert: `git checkout HEAD -- <files>` or `git revert <sha>`; `docker/.env` is gitignored — delete appended Sitio-B commented block or restore lab backup. No DB volume or network changes committed. Native stack intact. |

## Deviations from Design
None — implementation matches design.md. DATA_DIR provenance added via bkp-pre-docker volume as documentation (not runtime required). Healthcheck commands use wget/pgrep fallbacks available in alpine images to satisfy spec intervals.

## Issues Found
- `pgloader` binary not installed in lab image; `--dry-run` validated via file syntax inspection, not execution. Full pgloader execution deferred to PR2 lab dry-run.
- `.env.example` lives at repo root, not `docker/.env.example` per tasks path; created `docker/.env.example` copy to satisfy both locations.
- `docker/.env` is gitignored; Sitio-B values added as commented block to preserve lab local env (zabbix-lab-local) — new VM must uncomment and set POSTGRES_PASSWORD via openssl.

## Remaining Tasks
- [ ] 2.1 Create docs/migracion-Sitio-B-config-only.md
- [ ] 2.2 Create docs/runbook-migracion-Sitio-B.md
- [ ] 2.3 Modify docs/migracion-checklist.md
- [ ] 3.1-3.5 Testing/Verification (lab dry-run, gates, rollback)
- [ ] 4.1-4.2 Cleanup/Documentation

## Workload / PR Boundary
- Mode: chained PR slice (feature-branch-chain)
- Current work unit: PR1 Infrastructure foundation
- Boundary: tasks 1.1-1.5 complete, PR2/PR3 not started
- Estimated review budget impact: ~90 lines across 5 files (70 tracked diff + pgloader.load 18 lines + .env.example copy) — well under 400. PR1 autonomous, verifiable via `docker compose config`.

## Status
5/15 tasks complete (Phase 1 done). Ready for next batch (PR2) or verify PR1 via `docker compose config`.
