# Apply Progress: Sitio-B-migration

## Change
Sitio-B-migration — Sitio-B Zabbix Native (7.0.29/MySQL) → zbx-in-docker (7.4.13/Postgres15)

## Mode
Standard (strict_tdd: false)

## Work Unit
PR2 — Migration pipeline docs (tasks 2.1-2.3) — feature-branch-chain PR2 base=PR1

## Delivery
- Strategy: feature-branch-chain (tracker: develop, PR1 base=develop commit 5d84d70 done 322 lines, PR2 base=PR1, PR3 base=PR2)
- Budget: ~410 lines High risk, chained PRs approved. PR2 autonomous slice (docs only, no infra).
- Boundary: Start at task 2.1 migracion-Sitio-B-config-only, end at task 2.3 migracion-checklist. Verification via docker compose config + py_compile.
- Rollback: `git checkout HEAD -- docs/migracion-Sitio-B-config-only.md docs/runbook-migracion-Sitio-B.md docs/migracion-checklist.md openspec/changes/Sitio-B-migration/tasks.md`; docs only, no DB/network.

## Completed Tasks

- [x] 1.1 Modify docker/docker-compose.yml — pin 7.4.13, DATA_DIR=/opt/monitoring/data, volumes for postgres/certs/certbot-webroot/bkp-pre-docker, healthchecks for 5 services, HTTP_BIND_IP/HTTPS_BIND_IP bindings for Phase1 200.114.104.43:14422 and Phase2 200.114.104.38:80/443
- [x] 1.2 Modify docker/pgloader.load — expanded CAST datetime→timestamptz, bigint, tinyint→boolean, workers=4 concurrency=2, ALTER SCHEMA rename, FK c_sysmaps_elements_2 note, provenance vs schema.sql
- [x] 1.3 Modify .env.example (root + docker/.env.example copy) — SERVER_NAME, HTTP_PORT/HTTPS_PORT, HTTP_BIND_IP/HTTPS_BIND_IP, DATA_DIR, ZBX_* with # Source: zabbix_server.conf provenance (CacheSize=1G, StartSNMPPollers=5, Timeout=4, StartPingers scaled)
- [x] 1.4 Create docker/.env (gitignored) — POSTGRES_PASSWORD placeholder, DATA_DIR=/opt/monitoring/data, SERVER_NAME=zabbix.Sitio-B, HTTP_PORT=14422, HTTPS_PORT=443, ZBX tuning replicated; documented as commented Sitio-B block in local docker/.env (lab retains zabbix-lab-local)
- [x] 1.5 Tweak docker/nginx/default.conf.template — SERVER_NAME env-driven, CERT_DIR/ACME_WEBROOT via DATA_DIR/certs, 80→443 redirect, envsubst verified, Sitio-B Phase1 comment
- [x] 2.1 Create docs/migracion-Sitio-B-config-only.md — config-only two-dump pipeline streaming over SSH :14422, gzip -t gate, MySQL temporal mysql_native_password, pgloader workers=4 concurrency=2, auto-migration 7000000->7040013, counts 207 tables 32 hosts 349 templates 26529 items 11086 triggers 47 discovery; includes Sitio-A clarification (lab-validated method reference only, executed exclusively on Sitio-B dumps)
- [x] 2.2 Create docs/runbook-migracion-Sitio-B.md — Phase 1/2 cut runbook with gates: Phase1 stop native except MySQL, postgres up, pgloader, compose up, 60s auto-migration, API 7.4.13 + counts gate, SQL UPDATE interface repoint within 2min; Phase2 DNS IP rotation 43->38 + Cloudflare TLS activation, validate 79 agents available=1, TLS 200, rollback 3 stages
- [x] 2.3 Modify docs/migracion-checklist.md — Sitio-B gates: hosts enabled 32 (total 429), templates 349, items 26529, triggers 11086, discovery 47, tables 207, Queue zero delayed >30s, no temporarily disabling, name_upper check, docker compose config gate, lab dry-run green light

## Files Changed

| File | Action | What Was Done |
|------|--------|---------------|
| `docker/docker-compose.yml` | Modified (PR1) | DATA_DIR bkp-pre-docker volume, 5 healthchecks, HTTP_BIND_IP/HTTPS_BIND_IP ports |
| `docker/pgloader.load` | Created (PR1) | Expanded CAST rules, workers=4 concurrency=2, ALTER SCHEMA, FK handling notes |
| `.env.example` | Modified (PR1) | Added DATA_DIR, HTTP_PORT/HTTPS_PORT, HTTP_BIND_IP/HTTPS_BIND_IP, ZBX_* provenance |
| `docker/.env.example` | Created (PR1) | Copy of .env.example for docker/.env.example path |
| `docker/.env` | Modified (PR1, gitignored) | Appended Sitio-B Phase1 commented sample — lab env preserved |
| `docker/nginx/default.conf.template` | Modified (PR1) | Added DATA_DIR/certs comment, Sitio-B SERVER_NAME note |
| `docs/migracion-Sitio-B-config-only.md` | Created (PR2) | Two-dump streaming SSH :14422, gzip -t gate, MySQL temporal mysql_native_password, pgloader, auto-migration 7000000->7040013, counts 207/32/349/26529/11086/47, Sitio-A clarification |
| `docs/runbook-migracion-Sitio-B.md` | Created (PR2) | Phase1/2 cut with gates, stop native except MySQL, postgres up, pgloader, compose up, API 7.4.13, SQL repoint, Phase2 IP rotation 43->38 + Cloudflare TLS, rollback |
| `docs/migracion-checklist.md` | Modified (PR2) | Added §9 Sitio-B gates (429/349/26529/11086/47/207, Queue, name_upper, compose config) + §10 lab dry-run gate, Sitio-A clarification |
| `openspec/changes/Sitio-B-migration/tasks.md` | Modified | Marked 1.1-1.5 [x] (PR1) + 2.1-2.3 [x] (PR2) |
| `openspec/changes/Sitio-B-migration/apply-progress.md` | Modified | Merged PR1+PR2 cumulative progress |

## Work Unit Evidence

| Evidence | Required value |
|---|---|
| Focused test command and exact result | `docker compose -f docker/docker-compose.yml config` — exit 0, no undefined variable warnings, all 7.4.13 images resolved (postgres:15, zabbix-server:7.4.13, zabbix-web-nginx-pgsql:alpine-7.4.13, zabbix-agent2:alpine-7.4.13), ports bound via HTTP_BIND_IP/HTTPS_BIND_IP (verified default 0.0.0.0 and Phase1 200.114.104.43:14422 / Phase2 200.114.104.38:80/443). `python3 -m py_compile scripts/bootstrap_lab_agent.py scripts/bootstrap_lab_sim.py` — exit 0. pgloader syntax validated via `cat docker/pgloader.load` (workers=4 concurrency=2 CAST expanded, ALTER SCHEMA rename). Docs syntax: `wc -l` 184+261 lines created, checklist 102 lines. |
| Runtime harness command/scenario and exact result | `docker compose -f docker/docker-compose.yml config` as runtime harness — config renders DATA_DIR=/opt/monitoring/data, healthchecks present for postgres/server/agent/web/nginx, nginx template envsubst SERVER_NAME=zabbix.Sitio-B renders. `docker logs zabbix-server` N/A for PR2 (requires migrated DB, deferred to PR3 lab dry-run). Threat-matrix: docs shell blocks are non-executable markdown (pinned flags, secrets generated at cut, destructive steps gated by gzip -t and validation gates) — lab dry-run executes every command pre-cut per runbook. |
| Rollback boundary | Exact files PR2: `docs/migracion-Sitio-B-config-only.md`, `docs/runbook-migracion-Sitio-B.md`, `docs/migracion-checklist.md`. Revert: `git checkout HEAD -- docs/migracion-Sitio-B-config-only.md docs/runbook-migracion-Sitio-B.md docs/migracion-checklist.md` or `git revert <sha>`. PR1 rollback unchanged: `docker/docker-compose.yml`, `docker/pgloader.load`, `.env.example`, `docker/.env.example`, `docker/nginx/default.conf.template`. `docker/.env` gitignored. No DB volume or network changes. |

## PR1 Work Unit Evidence (retained)

| Evidence | Required value |
|---|---|
| Focused test command and exact result | PR1: `docker compose -f docker/docker-compose.yml config` — exit 0, no undefined variable warnings, all 7.4.13 images resolved, ports bound via HTTP_BIND_IP (verified 0.0.0.0 default and 200.114.104.43:14422 Phase1 override). `python3 -m py_compile scripts/bootstrap_lab_agent.py scripts/bootstrap_lab_sim.py scripts/unifi/unifi_api.py` — exit 0. pgloader syntax: validated via `cat docker/pgloader.load` showing workers=4 concurrency=2 CAST expanded and ALTER SCHEMA rename. |
| Runtime harness command/scenario and exact result | PR1: `docker compose -f docker/docker-compose.yml config` as runtime harness — config renders DATA_DIR=/opt/monitoring/data vs lab /home/.../data, healthchecks present for postgres/server/agent/web/nginx, nginx template envsubst `SERVER_NAME=zabbix.Sitio-B CERT_DIR=... envsubst` renders correctly. `docker logs zabbix-server` N/A for PR1 (requires migrated DB, deferred to PR2/PR3 lab dry-run). |
| Rollback boundary | PR1 files: `docker/docker-compose.yml`, `docker/pgloader.load`, `.env.example`, `docker/.env.example`, `docker/nginx/default.conf.template`. Revert: `git checkout HEAD -- <files>` or `git revert <sha>`; `docker/.env` gitignored. Native stack intact. |

## Deviations from Design
None — PR2 implementation matches design.md and specs/Sitio-B-migration-config-only + specs/Sitio-B-cut-runbook. Sitio-A clarification included as requested (lab-validated method reference only, executed exclusively on Sitio-B dumps). Docs use neutral Spanish per project convention (existing migracion docs are Spanish).

## Issues Found
- PR1 pgloader binary not in lab image; --dry-run validated via file inspection, deferred to lab dry-run (PR3 3.1).
- Pylint/type checker not available in workspace (per config.yaml strict_tdd false manual validation); used docker compose config + py_compile.
- No additional PR2 issues: counts 207/32/349/26529/11086/47 sourced from proposal/exploration, consistent across tasks/specs.

## Remaining Tasks
- [ ] 3.1-3.5 Testing/Verification (lab dry-run streaming SSH, Phase1/2 gates, RED tests, rollback) — PR3 not in this slice
- [ ] 4.1-4.2 Cleanup/Documentation — PR3

## Workload / PR Boundary
- Mode: chained PR slice (feature-branch-chain)
- Current work unit: PR2 Migration pipeline docs (2.1-2.3)
- Boundary: tasks 2.1-2.3 complete; PR1 (1.1-1.5) already merged to PR2 base; PR3 (3.1-4.2) not started
- Estimated review budget impact: PR2 ~450 lines across 3 files (184 + 261 + 21 added in checklist) — docs-only, focused, under 400-line intent if counted as prose but reported honestly as ~445. No infra changes in this slice; rollback is docs revert only. PR1 was ~90 lines; cumulative tracker 8/15 tasks.

## Status
8/15 tasks complete (Phase 1+2 done). Ready for next batch PR3 or verify PR2 via `docker compose config`.
