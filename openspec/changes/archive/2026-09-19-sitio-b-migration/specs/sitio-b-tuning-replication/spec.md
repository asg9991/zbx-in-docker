# Sitio-B Tuning Replication Specification

## Purpose

ZBX_* tuning parameters derived from source zabbix_server.conf for Sitio-B workload (79 hosts, 26,529 items, ~46 NVPS) applied to zbx-in-docker 7.4.13 stack.

## Requirements

### Requirement: Cache Size Replication

The system MUST replicate source CacheSize=1G configuration to ZBX_CACHESIZE.

#### Scenario: CacheSize applied

- GIVEN source zabbix_server.conf has CacheSize=1G
- WHEN .env sets ZBX_CACHESIZE=1G
- THEN zabbix-server starts with configuration cache 1 GB
- AND no "configuration cache is full" warnings in log

### Requirement: Value Cache Size Replication

The system MUST configure ZBX_VALUECACHESIZE based on source ValueCacheSize or calculated from item count.

#### Scenario: ValueCacheSize applied

- GIVEN source zabbix_server.conf ValueCacheSize value (or default if unset)
- WHEN .env sets ZBX_VALUECACHESIZE matching source or scaled for 26,529 items
- THEN zabbix-server starts with value cache configured
- AND value cache utilization stays <80% under load

### Requirement: Poller and Trapper Tuning

The system MUST replicate StartPollers, StartTrappers, StartPreprocessors, StartDBSyncers from source or scale for Sitio-B NVPS.

#### Scenario: Poller count applied

- GIVEN source StartPollers value
- WHEN .env sets ZBX_STARTPOLLERS matching source or minimum 30 for 46 NVPS
- THEN zabbix-server starts with configured poller count
- AND queue remains empty under normal load

#### Scenario: Trapper count applied

- GIVEN source StartTrappers value
- WHEN .env sets ZBX_STARTTRAPPERS matching source or minimum 10
- THEN zabbix-server starts with configured trapper count
- AND active agent data ingestion has no backlog

#### Scenario: Preprocessor and DBSyncer counts applied

- GIVEN source StartPreprocessors, StartDBSyncers values
- WHEN .env sets ZBX_STARTPREPROCESSORS and ZBX_STARTDBSYNCERS
- THEN zabbix-server starts with configured counts
- AND preprocessing queue remains empty

### Requirement: Pingers and Unreachable Tuning

The system MUST configure StartPingers, UnreachableDelay, UnreachablePeriod based on 79 monitored hosts.

#### Scenario: Pinger count applied

- GIVEN 79 monitored hosts (vs Sitio-A's 123 hosts with 400 pingers native)
- WHEN .env sets ZBX_STARTPINGERS scaled from source (minimum 5, maximum 50)
- THEN zabbix-server starts with configured pinger count
- AND ICMP checks complete within timeout

#### Scenario: Unreachable handling applied

- GIVEN source UnreachableDelay, UnreachablePeriod values
- WHEN .env sets ZBX_UNREACHABLEDELAY and ZBX_UNREACHABLEPERIOD
- THEN host availability transitions match source behavior
- AND no flapping on 79 hosts

### Requirement: Timeout and SNMP Poller Tuning

The system MUST replicate Timeout=4 and StartSNMPPollers=5 from source zabbix_server.conf.

#### Scenario: Timeout applied

- GIVEN source zabbix_server.conf has Timeout=4
- WHEN .env sets ZBX_TIMEOUT=4
- THEN zabbix-server uses 4 second timeout for all checks
- AND no check timeouts under normal network conditions

#### Scenario: SNMP Poller count applied

- GIVEN source StartSNMPPollers=5
- WHEN .env sets ZBX_STARTSNMPPOLLERS=5
- THEN zabbix-server starts with 5 SNMP pollers
- AND SNMP checks for 79 hosts complete without queue buildup

### Requirement: Trend and History Cache Tuning

The system MUST configure TrendCacheSize and HistoryCacheSize based on source values or Sitio-B item volume.

#### Scenario: Trend cache applied

- GIVEN source TrendCacheSize value
- WHEN .env sets ZBX_TRENDCACHESIZE matching source or scaled for 26,529 items
- THEN zabbix-server starts with trend cache configured
- AND trend calculation completes without cache flush warnings

#### Scenario: History cache applied

- GIVEN source HistoryCacheSize value
- WHEN .env sets ZBX_HISTORYCACHESIZE matching source or scaled
- THEN zabbix-server starts with history cache configured
- AND history write performance sustained at 46 NVPS

### Requirement: Configuration Source Documentation

The system MUST document all ZBX_* values with traceability to source zabbix_server.conf.

#### Scenario: Tuning provenance documented

- GIVEN .env.example updated with Sitio-B ZBX_* values
- WHEN runbook reviewed
- THEN each ZBX_* has comment: # Source: zabbix_server.conf CacheSize=1G
- AND deviations from source justified in runbook