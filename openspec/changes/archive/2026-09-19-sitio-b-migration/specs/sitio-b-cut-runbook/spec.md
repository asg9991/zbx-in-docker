# Sitio-B Cut Runbook Specification

## Purpose

Phase 1/2 cut procedure with IP rotation and validation gates for migrating Sitio-B from native Zabbix to zbx-in-docker on new VM (200.114.104.43:14422 → 200.114.104.38).

## Requirements

### Requirement: Phase 1 - HTTP Cut on New IP

The system MUST execute Phase 1 cut: stop native services, start docker stack on new VM IP 200.114.104.43:14422 via HTTP (no TLS), validate, and repoint Zabbix server host.

#### Scenario: Native service shutdown

- GIVEN native Zabbix stack running on source VM
- WHEN systemctl stops zabbix-server, zabbix-agent, nginx, php8.3-fpm
- AND MySQL remains RUNNING (pgloader source)
- THEN native API on :8080 returns connection refused
- AND MySQL accepts connections on 3306

#### Scenario: Docker stack startup on new VM

- GIVEN new VM provisioned with Docker 24+, /opt/monitoring/data on 150–200G volume
- WHEN docker compose up -d postgres (wait healthy) → pgloader import → docker compose up -d
- THEN all containers healthy: postgres, zabbix-server, zabbix-web, nginx, zabbix-agent2
- AND zabbix-server logs show auto-migration 7000000→7040013 complete

#### Scenario: Phase 1 validation gates

- GIVEN docker stack running on 200.114.104.43:14422
- WHEN HTTP GET to / returns 200
- AND API jsonrpc.php returns version 7.4.13
- AND Administration → Queue shows no delayed items
- THEN Phase 1 validation passes

#### Scenario: Zabbix server host repoint

- GIVEN Phase 1 validation passed
- WHEN SQL executes: UPDATE interface SET dns='zabbix-agent', useip=0 WHERE hostid=(SELECT hostid FROM hosts WHERE host='Zabbix server')
- THEN Zabbix server host shows agent available=1 within 2 minutes
- AND no "temporarily disabling" messages in server log

### Requirement: Phase 2 - IP Rotation and TLS

The system MUST execute Phase 2: coordinate DNS/IP rotation from 200.114.104.43 to 200.114.104.38 and enable Cloudflare TLS.

#### Scenario: DNS/IP rotation coordination

- GIVEN Phase 1 stable for observation period
- WHEN DNS A record for zabbix.Sitio-B updated from 200.114.104.43 to 200.114.104.38
- AND firewall allows 80/443 on new IP
- THEN all 79 agents report available=1 within DNS TTL window
- AND SELECT host, available FROM hosts WHERE status=0 returns all 1

#### Scenario: Cloudflare TLS activation

- GIVEN DNS resolves to 200.114.104.38
- WHEN Cloudflare Origin CA cert provisioned for SERVER_NAME
- AND nginx configured with TLS on 443, redirect 80→443
- THEN HTTPS access to SERVER_NAME returns 200 with valid cert
- AND HTTP redirects to HTTPS

### Requirement: Rollback Procedures

The system MUST provide rollback at three stages with documented time bounds.

#### Scenario: Rollback during cut (before validation)

- GIVEN cut in progress, validation not yet passed
- WHEN docker compose stop && systemctl start zabbix-server zabbix-agent nginx php8.3-fpm mysql
- THEN native API on :8080 returns 200 within 5 minutes
- AND all 79 agents report available

#### Scenario: Rollback post-cut (within 1 week)

- GIVEN Phase 1/2 complete, native services masked but packages intact
- WHEN DNS/IP reverted to 200.114.104.38 → native
- AND native stack started from masked state
- THEN service restored without data loss
- AND fresh pg_dump available for PostgreSQL recovery if needed

#### Scenario: Post-stabilization decommission

- GIVEN 1 week stable operation on docker stack
- WHEN systemctl mask zabbix-server zabbix-agent nginx mysql
- THEN native services cannot auto-start
- AND old VM decommissioned per Sitio-B process

### Requirement: Validation Gates with Sitio-B Counts

The system MUST enforce specific count-based gates matching Sitio-B inventory.

#### Scenario: Inventory count gates

- GIVEN migrated stack running
- WHEN validation queries executed
- THEN hosts enabled: 32 (total 429 including templates)
- AND templates: 349
- AND items: 26,529
- AND triggers: 11,086
- AND discovery rules: 47
- AND tables: 207

#### Scenario: Queue and preprocessing health

- GIVEN migrated stack running 5+ minutes
- WHEN Administration → Queue inspected
- THEN zero items delayed >30 seconds
- AND preprocessing workers not saturated
- AND no "temporarily disabling" in server log