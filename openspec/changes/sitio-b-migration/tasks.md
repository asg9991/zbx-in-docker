# Tasks: Sitio-B Zabbix Native → zbx-in-docker Migration

## Review Workload Forecast

| Field | Value |
|-------|-------|
| Estimated changed lines | ~410 |
| 400-line budget risk | **High** |
| Chained PRs recommended | **Yes** |
| Delivery strategy | ask-on-risk |
| Chain strategy | feature-branch-chain |
| Decision needed before apply | **Yes** |

**Plain-text guard lines (must match downstream):**
```
Decision needed before apply: Yes
Chained PRs recommended: Yes
Chain strategy: feature-branch-chain
400-line budget risk: High
```

> **Rationale**: 9 file changes (3 major docker modifications, 2 new doc files, 1 new .env, 1 checklist modify, 1 pgloader adaptation), 2 new runbook/doc files, threat-matrix RED tests, and config pipeline setup. Estimated ~410 lines of changes across multiple concerns (infra, migration pipeline, tuning, docs, validation). Chained PRs required to keep each diff focused under the 400-line review budget.

---

## Suggested Work Units

| Unit | Goal | Likely PR | Focused test command | Runtime harness | Rollback boundary |
|------|------|-----------|----------------------|-----------------|-------------------|
| PR 1 | Infrastructure foundation: docker-compose, .env.example, pgloader.load | PR 1 | `docker compose config`; `pgloader -f pgloader.load --dry-run` | `docker compose up -d`; `docker logs zabbix-server` | Revert compose/.env changes; native stack intact |
| PR 2 | Migration pipeline: docs config-only, checklist gates | PR 2 | Lab dry-run: `bash scripts/lab-dry-run.sh`; `docker compose config` | `docker compose config`; API `host.get` validation | Revert doc changes; cut gates reset |
| PR 3 | Tuning and Phase 1/2 runbook | PR 3 | `docker compose up` healthchecks; `zabbix_server` log grep upgrade | `docker compose config`; API jsonrpc.php version | Re-run cut with original .env; native stack preserved |

---

## Phase 1: Infrastructure / Foundation

- [x] **1.1** Modify `docker/docker-compose.yml`: pin all Zabbix images to `7.4.13`, set `DATA_DIR=/opt/monitoring/data`, add volume mounts for `${DATA_DIR}/postgres`, `${DATA_DIR}/certs`, `${DATA_DIR}/certbot-webroot`, `${DATA_DIR}/bkp-pre-docker`; add healthchecks (postgres: `pg_isready`, zabbix-server: API version, zabbix-web: `/api_jsonrpc.php`, nginx: `/`, zabbix-agent2: `agent.ping`); bind HTTP to `200.114.104.43:14422` Phase 1, Phase 2 to `200.114.104.38:80/443`.
- [x] **1.2** Modify `docker/pgloader.load`: add expanded CAST rules for 7.0→7.4 datetime→timestamptz (zero-dates-to-null), bigint unsigned preservation, tinyint→boolean; add FK handling for known `c_sysmaps_elements_2` on empty images table; set workers=4, concurrency=2, multiple readers per thread, rows per range=50000; add `ALTER SCHEMA 'zabbix' RENAME TO 'public'`; validate against upstream `database/postgresql/schema.sql` column defaults.
- [x] **1.3** Modify `docker/.env.example`: add `SERVER_NAME`, `HTTP_PORT`, `HTTPS_PORT`, `DATA_DIR`, and `ZBX_*` tuning variables with provenance comments (`# Source: zabbix_server.conf CacheSize=1G`); add `POSTGRES_PASSWORD` placeholder; document all values traceable to source config.
- [x] **1.4** Create `docker/.env` (gitignored): set `POSTGRES_PASSWORD`, `DATA_DIR=/opt/monitoring/data`, `SERVER_NAME=zabbix.Sitio-B`, `HTTP_PORT=14422`, `HTTPS_PORT=443`, tuning values replicated from source `zabbix_server.conf` (`ZBX_CACHESIZE=1G`, `ZBX_STARTPOLLERS`, `ZBX_STARTPINGERS`, `ZBX_TIMEOUT=4`, `ZBX_START SNMPPOLLERS=5`).
- [x] **1.5** Tweak `docker/nginx/default.conf.template`: ensure `SERVER_NAME` is env-driven via `${SERVER_NAME}`, certs path `${DATA_DIR}/certs`, optional 80→443 redirect; verify envsubst substitution works with new variables.

---

## Phase 2: Core Implementation

- [x] **2.1** Create `docs/migracion-Sitio-B-config-only.md`: config-only migration guide deriving from Sitio-A pattern — two-dump pipeline (`mysqldump --no-data --single-transaction --quick --no-tablespaces` schema + `mysqldump --ignore-table` for 7 history/trends tables config-only); stream over SSH with gzip `gzip -t` gate; MySQL temporal container with `mysql_native_password`; pgloader execution with adapted load file; auto-migration validation (7000000→7040013); post-migration count gates (207 tables, 32 hosts, 349 templates, 26,529 items, 11,086 triggers, 47 discovery).
- [x] **2.2** Create `docs/runbook-migracion-Sitio-B.md`: Phase 1/2 cut runbook with gates — Phase 1: stop native `zabbix-server/zabbix-agent/nginx/php-fpm` (MySQL stays UP); `docker compose up -d postgres` → import schema+config dumps → pgloader → `docker compose up -d` → 60s auto-migration → API gate (7.4.13) + counts gate; SQL `UPDATE interface SET dns='zabbix-agent', useip=0 WHERE hostid=(SELECT hostid FROM hosts WHERE host='Zabbix server') AND type=1`; repoint within 2 min; Phase 2: DNS IP rotation 43→38 + Cloudflare TLS activation; validate all 79 agents `available=1`; TLS handshake 200.
- [x] **2.3** Modify `docs/migracion-checklist.md`: apply Sitio-B-specific gates — hosts enabled: 32 (total 429 including templates); templates: 349; items: 26,529; triggers: 11,086; discovery rules: 47; tables: 207; Queue: zero items delayed >30 seconds; no "temporarily disabling"; `name_upper` check after API host creation; `docker compose config` gate; lab dry-run green light.

---

## Phase 3: Testing / Verification

- [ ] **3.1** Execute lab dry-run: stream fresh dumps over SSH from Sitio-B source VM → MySQL temporal container → pgloader → start `zabbix-server:7.4.13` → capture auto-migration logs → validate zero ERROR lines (except known FK warning) → validate counts match (207 tables, 32 hosts, 349 templates, 26,529 items, 11,086 triggers, 47 discovery).
- [ ] **3.2** Validate Phase 1 gates: HTTP GET to `/` returns 200 on `200.114.104.43:14422`; API jsonrpc.php returns version 7.4.13; Administration → Queue shows no delayed items; SQL `UPDATE interface` executes; Zabbix server host `available=1` within 2 min; no "temporarily disabling" in logs.
- [ ] **3.3** Validate Phase 2 gates: DNS A record updated from 200.114.104.43 to 200.114.104.38; firewall allows 80/443 on new IP; all 79 agents report `available=1` within DNS TTL window; `SELECT host, available FROM hosts WHERE status=0` returns all 1; Cloudflare Origin CA cert provisioned; HTTPS access to `SERVER_NAME` returns 200 with valid cert; HTTP redirects to HTTPS.
- [ ] **3.4** Execute RED tests from threat matrix (applicable row propagates unchanged):
    - Lab dry-run executes every command pre-cut (verify each step in dry-run scenario)
    - `docker compose config` validation passes without errors
    - Pinned flags; secrets generated at cut; destructive steps gated by validation
- [ ] **3.5** Validate rollback: during cut (before validation) `docker compose stop` → `systemctl start zabbix-server zabbix-agent nginx php8.3-fpm mysql` → native API on :8080 returns 200 within 5 min; post-cut within 1 week: DNS/IP reverted to 38 → native stack started from masked state → service restored without data loss.

---

## Phase 4: Cleanup / Documentation

- [ ] **4.1** Review all modified/new files for accuracy; update comments and provenance traceability (`# Source: zabbix_server.conf ...`) across `.env.example`, `pgloader.load`, `runbook-migracion-Sitio-B.md`.
- [ ] **4.2** Remove any temporary code or placeholder values; ensure `.env` secrets are rotated if exposed; document any `diag_tmp` user scope confirmed for Sitio-B dump.

---

## Implementation Order

Recommended order: **Phase 1 → Phase 2 → Phase 3 → Phase 4**. Phase 1 must complete first because Phase 2, 3, and 4 all depend on the docker compose foundation, .env configuration, and pgloader adaptation being in place. Phase 2 (doc creation) can proceed in parallel with Phase 1 once the design is frozen, but the runbook requires the infrastructure from Phase 1 to validate gates. Phase 3 testing depends on Phase 1+2 being complete. Phase 4 cleanup is last.

---

## Review Workload Forecast (summary)

- Estimated changed lines: **~410**
- 400-line budget risk: **High**
- Chained PRs recommended: **Yes** (feature-branch-chain: PR 1 base = feature/tracker branch; PR 2 base = PR 1 branch; PR 3 base = PR 2 branch)
- Delivery strategy: **ask-on-risk** — decision needed before apply confirmed above
- Decision needed before apply: **Yes** — user must select chain strategy before sdd-apply proceeds
- Suggested work-unit PR split: PR 1 (infra foundation), PR 2 (migration pipeline + docs), PR 3 (tuning + runbook)

### Next Step

Ready for implementation (sdd-apply) **once the user confirms the chain strategy** (feature-branch-chain with PR 1→PR 2→PR 3 ordering). Pending user decision on chained PRs before apply.