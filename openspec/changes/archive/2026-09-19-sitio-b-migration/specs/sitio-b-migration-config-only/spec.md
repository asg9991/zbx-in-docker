# Sitio-B Migration Config-Only Specification

## Purpose

Config-only migration pipeline for Sitio-B: schema + data without history/trends tables from Zabbix 7.0.29 (MySQL) to zbx-in-docker 7.4.13 (PostgreSQL 15) on new VM.

## Requirements

### Requirement: Two-Dump Migration Pipeline

The system MUST produce two filtered dumps from the source MySQL database: a schema-only dump (--no-data) and a config-only data dump excluding 7 history/trends tables.

#### Scenario: Schema-only dump creation

- GIVEN source MySQL 8.0.45 database accessible
- WHEN mysqldump runs with --no-data --single-transaction --quick --no-tablespaces
- THEN schema dump contains 207 CREATE TABLE statements
- AND dump completes without timeout

#### Scenario: Config-only data dump creation

- GIVEN source MySQL 8.0.45 database accessible
- WHEN mysqldump runs with --ignore-table for history, history_uint, history_str, history_text, history_log, trends, trends_uint
- THEN data dump excludes all INSERT statements for those 7 tables
- AND dump size is ~5.2 MB gzipped (from ~1.8 GB raw)

### Requirement: MySQL Temporal Container Import

The system MUST import both dumps into a temporary mysql:8.0 container with mysql_native_password authentication for pgloader compatibility.

#### Scenario: Temporal MySQL container startup

- GIVEN Docker network zbx-in-docker_backend exists
- WHEN mysql:8.0 container starts with --default-authentication-plugin=mysql_native_password
- THEN container accepts connections from pgloader container
- AND authentication succeeds for root user

#### Scenario: Dump import into temporal MySQL

- GIVEN temporal MySQL container is healthy
- WHEN schema dump then config-only dump are piped into mysql client
- THEN 207 tables created with correct structure
- AND 437k rows imported (config tables only)

### Requirement: Pgloader Migration to PostgreSQL

The system MUST migrate from temporal MySQL to PostgreSQL 15 using pgloader with workers=4, concurrency=2, and datetime→timestamptz CAST handling.

#### Scenario: Pgloader execution

- GIVEN temporal MySQL and target PostgreSQL are both healthy
- WHEN pgloader runs with docker/dimitri:pgloader using adapted load file
- THEN 207 tables created in PostgreSQL
- AND 521 indexes recreated
- AND sequences reset
- AND zero blocking errors (known FK c_sysmaps_elements_2 on empty images table accepted)

#### Scenario: CAST handling for datetime columns

- GIVEN MySQL datetime columns in source
- WHEN pgloader applies CAST type datetime to timestamptz drop default drop not null using zero-dates-to-null
- THEN all datetime columns converted to timestamptz with NULL for zero dates
- AND no data truncation occurs

### Requirement: Auto-Migration Validation

The system MUST start Zabbix Server 7.4.13 against migrated PostgreSQL and validate automatic schema upgrade from 7.0.29 (DB version ~7000000) to 7.4.13 (DB version 7040013).

#### Scenario: Zabbix server auto-migration

- GIVEN migrated PostgreSQL database with 7.0.29 schema
- WHEN zabbix-server:7.4.13 starts against that database
- THEN server logs show upgrade steps 7000000→7040013
- AND zero ERROR level logs except known FK warning
- AND API responds with version 7.4.13

#### Scenario: Post-migration count validation

- GIVEN Zabbix server 7.4.13 running on migrated database
- WHEN API queries for inventory counts
- THEN hosts: 32 enabled (429 total including templates)
- AND templates: 349
- AND items: 26,529
- AND triggers: 11,086
- AND discovery rules: 47

### Requirement: Lab Dry-Run Gate

The system MUST complete a full lab dry-run streaming fresh dumps over SSH before production cut.

#### Scenario: Lab dry-run success

- GIVEN SSH access to source Sitio-B VM
- WHEN fresh dumps streamed over SSH to lab environment
- AND full pipeline executes (MySQL temporal → pgloader → Zabbix 7.4.13)
- THEN all validation gates pass (counts, API version, auto-migration logs)
- AND production cut is authorized to proceed