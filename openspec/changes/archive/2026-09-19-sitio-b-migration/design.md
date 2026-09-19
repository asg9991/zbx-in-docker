# Design: Sitio-B Zabbix 7.0.29/MySQL → zbx-in-docker 7.4.13/Postgres15 on New VM

## Technical Approach

Config-only migration on Sitio-A's validated two-dump pipeline, adapted for the 7.0→7.4 jump and new-VM topology. Two fresh dumps (schema `--no-data`; config `--ignore-table` × 7 history/trends tables) stream over SSH `:14422`, gzip → `/opt/monitoring/data/bkp-pre-docker`. Loaded into temporal `mysql:8.0` (`mysql_native_password`) on the backend network; pgloader (workers=4, concurrency=2, CAST, `reset sequences`) migrates into `postgres:15`. `zabbix-server:7.4.13` auto-upgrades 7000000→7040013 on first start; lab dry-run runs all gates pre-cut. Phase 1 serves HTTP `.43:14422`; Phase 2 rotates to `.38` + Cloudflare TLS (config-only). Native stays UP 1 week, then masked.

## Architecture Decisions

| # | Option | Tradeoff | Decision |
|---|--------|----------|----------|
| 1 | Dump transport | Local staging: `/tmp` risk, 2× transfer | **Stream SSH→gzip**, `--single-transaction`, `gzip -t` gate |
| 2 | MySQL→PG | apt pgloader / `mysqldump\|psql`: no FK/CAST/seq | **mysql:8.0 temporal + `dimitri/pgloader`** (proven on Sitio-A) |
| 3 | 7.0→7.4 schema | Manual tarball upgrade: drift path | **Server auto-migrate**; dry-run gate: logs 7000000→7040013, zero ERROR |
| 4 | Server repoint | API: needs API up | **SQL `UPDATE interface`** in runbook; script as fallback |
| 5 | Phasing | Single-step cut: blast radius | **Phase 1 HTTP → rotate `.38` + TLS config-only** |
| 6 | Tuning | Sitio-A profile verbatim: over-provisioned | **Replicate source conf** (`CacheSize=1G`, `StartSNMPPollers=5`, `Timeout=4`, `StartPingers` 5–50) |
| 7 | Data/rollback | Lab `/home` DATA_DIR | **`DATA_DIR=/opt/monitoring/data`**; native UP 1 week → `mask` |

Rationale: proven Sitio-A path, source-matched tuning, cheap rollback.

## Data Flow

```
MySQL (UP) ──mysqldump x2──ssh:14422+gzip──► bkp-pre-docker (gzip -t)
        │ zcat ▼
mysql-cfg ──pgloader──► postgres:15 ──server auto-migrate──► gates
        (Counts · API · Queue · logs) ──repoint──► Phase 1 HTTP .43:14422
        ──► Phase 2 rotation .38 + TLS
```

Persistence: `backend` internal; `frontend` via nginx only. Volumes: `${DATA_DIR}`/{postgres, certs, certbot-webroot, bkp-pre-docker}

## File Changes

| File | Action | Description |
|------|--------|-------------|
| `docker/docker-compose.yml` | Modify | `HTTP_BIND_IP`/`HTTPS_BIND_IP` bindings; healthchecks |
| `docker/pgloader.load` | Modify | Expanded CAST; runtime `pgloader-Sitio-B.load` untracked |
| `docker/.env.example` | Modify | `SERVER_NAME`, bind IPs, `DATA_DIR`, `ZBX_*` provenance |
| `docker/.env` | Create | Gitignored; secrets + tuning |
| `docker/nginx/default.conf.template` | Reuse | Env-driven TLS; optional `/zabbix/`→`/` redirect |
| `scripts/bootstrap_lab_agent.py` | Reuse | Repoint fallback |
| `docs/migracion-Sitio-B-config-only.md` | Create | Config-only guide |
| `docs/runbook-migracion-Sitio-B.md` | Create | Phase 1/2 cut, gates, rollback |
| `docs/migracion-checklist.md` | Modify | Sitio-B gates (32/429 hosts, 349 templates, 26,529 items, 11,086 triggers, 47 discovery, 207 tables) |

## Interfaces / Contracts

`pgloader-Sitio-B.load` (generated at cut):

```sql
LOAD DATABASE FROM mysql://root:cfg-tmp@mysql-cfg/zabbix
  INTO postgresql://zabbix:<POSTGRES_PASSWORD>@postgres/zabbix
WITH include drop, create tables, create indexes, reset sequences,
     workers = 4, concurrency = 2, multiple readers per thread, rows per range = 50000
CAST type datetime to timestamptz drop default drop not null using zero-dates-to-null
ALTER SCHEMA 'zabbix' RENAME TO 'public';
```

Gates: API 7.4.13; tables=207; hosts=32/429; templates=349; items=26,529; triggers=11,086; discovery=47. Repoint (runbook): `UPDATE interface SET dns='zabbix-agent', useip=0 WHERE hostid=(SELECT hostid FROM hosts WHERE host='Zabbix server') AND type=1;` Availability: `host, available FROM hosts WHERE status=0` → all 1.

## Testing Strategy

| Layer | What | How |
|-------|------|-----|
| Config | Compose/env validity | `docker compose config`, `py_compile scripts/*.py` |
| Integration | Full pipeline | Lab dry-run on streamed dumps: pgloader 0 errors, counts, migration logs |
| E2E | Cut gates + rollback | Phase 1 (HTTP 200, API 7.4.13, Queue, available=1 <2 min); Phase 2 (79 OK, TLS 200); native restore <5 min |

## Threat Matrix

| Boundary | Cases | Applicability | Design response | RED tests |
|----------|-------|---------------|-----------------|-----------|
| Documentation-like paths | Executable shell in runbook `.md` run verbatim | **Applicable**: new runbook/guide docs | Pinned flags; secrets generated at cut; destructive steps gated | Lab dry-run executes every command pre-cut; `docker compose config` |
| Git repository selection | `git -C`, paths | N/A — no programmatic git ops | — | — |
| Commit state | staged, `-a`, empty | N/A — no commit automation | — | — |
| Push state | branch, refspec | N/A — no push automation | — | — |
| PR commands | `--head`, env | N/A — no PR automation | — | — |

Applicable row propagates to tasks/RED tests unchanged.

## Migration / Rollout

Phased: lab dry-run (gate) → Phase 1 HTTP + gates → repoint → stability → Phase 2 rotation (TTL lowered; 79 `available=1`) → 1-week → `mask` + decommission. Rollback per runbook. Tuning in gitignored `.env`; no feature flags.

## Open Questions

- [ ] VM access / Docker version / disk layout
- [ ] Full `zabbix_server.conf` snapshot for `ZBX_*` provenance
- [ ] `SERVER_NAME` DNS owner; CF orange vs grey
- [ ] Passive vs active agent counts