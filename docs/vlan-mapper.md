# vlan_mapper — mapa de VLANs para la LLD de los CHR

`scripts/vlan_mapper.py` corre **en el host de los CHR** (no en un contenedor),
lee el estado de las interfaces y sesiones PPP por SNMP y publica un JSON en un
item trapper del propio host. Zabbix lo usa como *master item* de la LLD de
VLANs y de la de dedicados.

## Por qué existe

El walk SNMP completo de `ifDescr` en un CHR con miles de sesiones PPP es caro y
además descubre interfaces dinámicas que no interesan. El mapper hace el walk
una vez, filtra y publica solo lo que la LLD necesita. La comparación medida
está en `odd/tasks/chr-snmp-walk-carga.md` del repo del cliente que lo pidió.

## Dónde corre

Fuera del repo, en `/opt/monitoring` del servidor del cliente. El instalador es
un cron (no un contenedor):

```cron
*/30 * * * *  python3 /opt/monitoring/vlan_mapper.py --config /opt/monitoring/vlan_mapper_config.json
*    * * * *  python3 /opt/monitoring/vlan_mapper.py --config /opt/monitoring/vlan_mapper_config.json --hw-only
```

El `--hw-only` actualiza CPU/disco/RAM por trapper cada minuto sin repetir el
walk de VLANs.

## Configuración

Un JSON por sitio (no se versiona en el genérico; vive en `client/` o en
`/opt/monitoring`):

| Clave | Qué define |
| --- | --- |
| `hosts` | equipos a mapear: host, IP, community |
| `snmp.session_oid` | OID de la tabla de sesiones PPP |
| `ppp.whitelist` | regex de las sesiones que cuentan como dedicados |
| `name_normalizations` | normalizaciones por regla, no por código |
| `trapper_host/keys` | a qué host e item se publica el JSON |

La **autoridad** de la whitelist es la macro del template en Zabbix
(`{$PPP.DEDICATED.MATCHES}`), no una copia en el repo.

## Regla del walk vacío

Si no hay sesiones PPP **ni** filas en la tabla de colas, el nodo no termina
PPPoE y el mapper publica un mapa **vacío a propósito**. La LLD de dedicados usa
ese item como master: sin valor nunca corre y los objetos viejos no se limpian.
Si hay sesiones pero la tabla de colas vino vacía, es un dispositivo
inconsistente y el mapper falla en vez de publicar un mapa vacío.

## Prueba

```bash
python3 scripts/test_vlan_mapper.py     # 49 tests, incluido en check_all.sh
```

Los fixtures (`scripts/fixtures/vlan_mapper/`) son **sintéticos**: réplica de la
forma de un walk real con nombres `pppoe-suscriptor-N`. No se versionan capturas
de producción.

## Alta en un sitio

1. Copiar el script y el config al servidor.
2. Crear el item trapper en el host (el template del cliente ya lo define).
3. Instalar el cron.
4. Verificar: el item publica, la LLD corre y los dedicados aparecen.
5. Documentar en `client/` qué equipos y qué whitelist aplican.
