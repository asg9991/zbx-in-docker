# Zabbix Docker Stack Delta Specification

## Purpose

Delta for zabbix-docker-stack: version pin to 7.4.13, DATA_DIR=/opt/monitoring/data, new VM network binding for Sitio-B migration.

## MODIFIED Requirements

### Requirement: Zabbix Version Pin

The system MUST pin all Zabbix images to 7.4.13 (server pgsql, web, agent2) and PostgreSQL to 15.
(Previously: version was parameterized or pinned to 7.4.8 in lab)

#### Scenario: Version pin enforced

- GIVEN docker-compose.yml with image tags
- WHEN docker compose config runs
- THEN zabbix-server image resolves to zabbix/zabbix-server-pgsql:alpine-7.4.13
- AND zabbix-web image resolves to zabbix/zabbix-web-nginx-pgsql:alpine-7.4.13
- AND zabbix-agent2 image resolves to zabbix/zabbix-agent2:alpine-7.4.13
- AND postgres image resolves to postgres:15

### Requirement: DATA_DIR Configuration

The system MUST use DATA_DIR=/opt/monitoring/data for all persistent volumes (postgres, certs, certbot-webroot, backup).
(Previously: DATA_DIR defaulted to /home/.../data in lab, /opt/monitoring/data in Sitio-A prod)

#### Scenario: DATA_DIR volume mapping

- GIVEN .env sets DATA_DIR=/opt/monitoring/data
- WHEN docker compose up -d
- THEN postgres volume mounts to ${DATA_DIR}/postgres
- AND nginx certs mount to ${DATA_DIR}/certs
- AND certbot-webroot mounts to ${DATA_DIR}/certbot-webroot
- AND backup directory mounts to ${DATA_DIR}/bkp-pre-docker

#### Scenario: DATA_DIR permissions

- GIVEN /opt/monitoring/data exists on new VM
- WHEN containers start
- THEN postgres container writes to /var/lib/postgresql/data (UID 999)
- AND nginx reads certs from /etc/nginx/certs (UID 101)
- AND no permission denied errors in logs

### Requirement: Network Binding for New VM

The system MUST bind exposed ports to new VM interface (200.114.104.43:14422 for Phase 1, 200.114.104.38:80/443 for Phase 2).
(Previously: lab used localhost or 0.0.0.0 binding)

#### Scenario: Phase 1 HTTP binding

- GIVEN .env sets HTTP_PORT=14422 and bind address 200.114.104.43
- WHEN docker compose up -d nginx
- THEN nginx listens on 200.114.104.43:14422
- AND HTTP access to http://200.114.104.43:14422 returns 200

#### Scenario: Phase 2 HTTPS binding

- GIVEN .env sets HTTP_PORT=80, HTTPS_PORT=443, bind address 200.114.104.38
- WHEN docker compose up -d nginx
- THEN nginx listens on 200.114.104.38:80 and 200.114.104.38:443
- AND HTTPS access returns valid TLS cert

### Requirement: Healthcheck Validation

The system MUST include healthchecks for all services with Sitio-B-appropriate intervals.

#### Scenario: Service healthchecks pass

- GIVEN docker compose up -d
- WHEN healthcheck intervals elapse
- THEN postgres: pg_isready -U zabbix -d zabbix (interval 10s, timeout 5s, retries 5)
- AND zabbix-server: API jsonrpc.php version check (interval 30s, timeout 10s)
- AND zabbix-web: HTTP /api_jsonrpc.php (interval 30s, timeout 10s)
- AND nginx: HTTP / (interval 30s, timeout 5s)
- AND zabbix-agent2: zabbix_get -s 127.0.0.1 -k agent.ping (interval 30s)

## ADDED Requirements

### Requirement: Sitio-B-Specific Environment Variables

The system MUST support Sitio-B-specific .env variables for migration.

#### Scenario: Sitio-B .env variables loaded

- GIVEN .env contains SERVER_NAME, POSTGRES_PASSWORD, DATA_DIR, ZBX_* tuning
- WHEN docker compose config
- THEN all variables substituted in compose file
- AND no undefined variable warnings