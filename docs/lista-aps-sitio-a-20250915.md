# Lista APs Sitio-A — Ping vs SNMP (2025-09-15 19:25 AR, desde zabbix-Sitio-A 10.0.0.4)

Verificado live: `ping -c1 -W1` + `snmpget Sitio-A_snmp` y contraste con `interface.available` de Zabbix (1=OK, 2=FAIL).

| Host | IP | Ping (live) | SNMP Zabbix | Estado |
|---|---|---|---|---|
| ap-base-11 | 10.0.0.44 | OK | OK | ✅ OK |
| ap-base-13 | 10.0.0.46 | OK | OK | ✅ OK |
| ap-base-14 | 10.0.0.47 | OK | OK | ✅ OK |
| ap-base-17 | 10.0.0.48 | OK | OK | ✅ OK |
| ap-base-18 | 10.0.0.49 | OK | OK | ✅ OK |
| ap-base-21 | 10.0.0.50 | OK | OK | ✅ OK |
| ap-base-22 | 10.0.0.51 | OK | OK | ✅ OK |
| ap-base-23 | 10.0.0.52 | OK | OK | ✅ OK |
| ap-base-6 | 10.0.0.54 | OK | OK | ✅ OK |
| ap-base-arrebeef | 10.0.0.45 | OK | OK | ✅ OK |
| ap-base-nautico-balneario | 10.0.0.55 | OK | OK | ✅ OK |
| ap-base-ptp-borrel | 10.0.0.56 | OK | OK | ✅ OK |
| ap-base-vina | 10.0.0.42 | OK | OK | ✅ OK |
| ap-base-vina-cliente | 10.0.0.43 | OK | OK | ✅ OK |
| ap-cliente-ptp-borrel | 10.0.0.57 | OK | OK | ✅ OK |
| ap-base-249 | 10.0.0.34 | OK | OK | ✅ OK* |
| ap-base-212 | 10.0.0.19 | FAIL | FAIL | ❌ ambos |
| ap-base-213 | 10.0.0.20 | FAIL | FAIL | ❌ ambos |
| ap-base-214 | 10.0.0.21 | FAIL | FAIL | ❌ ambos |
| ap-base-215 | 10.0.0.22 | FAIL | FAIL | ❌ ambos |
| ap-base-217 | 10.0.0.23 | FAIL | FAIL | ❌ ambos |
| ap-base-226 | 10.0.0.24 | FAIL | FAIL | ❌ ambos |
| ap-base-227 | 10.0.0.25 | FAIL | FAIL | ❌ ambos |
| ap-base-228 | 10.0.0.26 | FAIL | FAIL | ❌ ambos |
| ap-base-230 | 10.0.0.27 | FAIL | FAIL | ❌ ambos |
| ap-base-237 | 10.0.0.28 | FAIL | FAIL | ❌ ambos |
| ap-base-242 | 10.0.0.29 | FAIL | FAIL | ❌ ambos |
| ap-base-245 | 10.0.0.30 | FAIL | FAIL | ❌ ambos |
| ap-base-246 | 10.0.0.31 | FAIL | FAIL | ❌ ambos |
| ap-base-247 | 10.0.0.32 | FAIL | FAIL | ❌ ambos |
| ap-base-248 | 10.0.0.33 | FAIL | FAIL | ❌ ambos |
| ap-base-ptp-laluisa | 10.0.0.18 | FAIL | FAIL | ❌ ambos |

\* ap-base-249 es `10.0.0.34` pero ping OK aislado — probablemente mal asignado a VLAN 10.1 o ruteo puntual.

**Resumen:**
- **10.0.0.41/24 (eno2 local): 15/15 OK ambos** — sin falsos positivos post-tuneo.
- **10.0.0.16/16 (vía 10.0.0.10): 15/16 FAIL ambos** — partición real detrás de `10.0.0.10`. No es Zabbix.
- No se observa `SNMP OK + ping FAIL` estable — los que fallan, fallan ambos. Los casos `ping OK + SNMP OK` son la normalidad post-tuneo.

**Nota MKT 601:** `SW-ejemplo-601 (10.0.0.10)` mismo gateway — SNMP FAIL desde Sitio-A (`community public` y `Sitio-A_snmp` timeout) pero cliente ve OK desde otro origen. Ver mensaje puntual.
