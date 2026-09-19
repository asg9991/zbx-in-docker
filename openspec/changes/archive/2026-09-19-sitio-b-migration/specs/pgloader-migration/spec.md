# Pgloader Migration Delta Specification

## Purpose

Delta for pgloader-migration: adapted for 7.0→7.4 major version jump (CAST fallbacks, sequence reset, FK handling) for Sitio-B migration.

## MODIFIED Requirements

### Requirement: CAST Rules for 7.0→7.4 Schema

The system MUST handle MySQL datetime→PostgreSQL timestamptz conversion with zero-dates-to-null for Zabbix 7.0 schema.
(Previously: Sitio-A 7.4.8→7.4.13 used basic CAST; 7.0→7.4 requires expanded rules)

#### Scenario: datetime to timestamptz conversion

- GIVEN MySQL 7.0.29 schema with datetime columns (history.clock, trends.clock, etc.)
- WHEN pgloader applies: CAST type datetime to timestamptz drop default drop not null using zero-dates-to-null
- THEN all datetime columns become timestamptz with NULL for '0000-00-00 00:00:00'
- AND no "invalid input syntax for type timestamp" errors

#### Scenario: bigint unsigned handling

- GIVEN MySQL bigint unsigned columns (itemid, triggerid, etc.)
- WHEN pgloader applies: CAST type bigint to bigint drop default drop not null
- THEN values >2^63-1 preserved (Zabbix IDs stay within signed 64-bit)
- AND no overflow errors

#### Scenario: tinyint/smallint boolean handling

- GIVEN MySQL tinyint(1) used as boolean (flags, status columns)
- WHEN pgloader applies: CAST type tinyint to boolean drop default drop not null
- THEN 0→false, 1→true, NULL→NULL
- AND no data loss

### Requirement: Foreign Key Handling for 7.0 Schema

The system MUST handle known FK issues in 7.0→7.4 migration gracefully.

#### Scenario: Known FK c_sysmaps_elements_2 non-blocking

- GIVEN 7.0 schema has FK c_sysmaps_elements_2 on images table (empty in Sitio-B)
- WHEN pgloader encounters FK creation error
- THEN error logged as WARNING not ERROR
- AND migration continues (table empty, FK not required for operation)
- AND post-migration manual FK creation documented in runbook

#### Scenario: Other FKs created successfully

- GIVEN 7.0 schema has ~50 FKs across 207 tables
- WHEN pgloader runs with include drop, create tables, create indexes, reset sequences
- THEN all FKs except c_sysmaps_elements_2 created successfully
- AND referential integrity validated post-migration

### Requirement: Sequence Reset for 7.0→7.4

The system MUST reset all sequences after data load to match max(id)+1 for 7.4 auto-increment expectations.

#### Scenario: Sequence reset executed

- GIVEN pgloader option: reset sequences
- WHEN data load completes for all tables
- THEN SELECT setval(pg_get_serial_sequence('table','id'), COALESCE(max(id),0)+1) executed per table
- AND next INSERT gets correct auto-increment value
- AND no duplicate key errors on first post-migration API create

### Requirement: Worker Configuration for Sitio-B Volume

The system MUST use workers=4, concurrency=2, multiple readers per thread, rows per range=50000 for Sitio-B 437k row config dataset.
(Previously: Sitio-A used same; validated for 79 hosts config-only)

#### Scenario: Pgloader performance tuning

- GIVEN 437k rows across 200 config tables
- WHEN pgloader runs with workers=4 concurrency=2
- THEN migration completes in ~15 seconds
- AND memory usage stays <2 GB
- AND no worker crashes

## ADDED Requirements

### Requirement: Schema Validation Against Upstream

The system MUST validate migrated schema column defaults against upstream PostgreSQL 7.4.13 schema.sql.

#### Scenario: Column default validation

- GIVEN migrated PostgreSQL database
- WHEN information_schema.columns column_default compared to database/postgresql/schema.sql from 7.4.13 tarball
- THEN zero unexpected DEFAULT losses (Sitio-A found 63 columns with dropped DEFAULT)
- AND any differences documented with justification

### Requirement: Auto-Migration Log Capture

The system MUST capture Zabbix server 7.4.13 auto-migration logs (7000000→7040013) as validation gate.

#### Scenario: Auto-migration log validation

- GIVEN zabbix-server:7.4.13 starts on migrated database
- WHEN docker logs zabbix-server captured
- THEN logs contain upgrade step messages for each intermediate version
- AND final DB version reported as 7040013
- AND zero ERROR lines except known FK warning