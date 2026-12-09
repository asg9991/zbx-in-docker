-- Coordenadas de laboratorio para el Geomap (solo lab).
--
-- Carga location_lat / location_lon en el inventario de los equipos
-- simulados, alrededor de -34.6037, -58.3816. En un sitio real las
-- coordenadas se cargan por la UI (Inventario del host) o por API.
--
-- Uso:
--   docker exec -i zabbix-postgres psql -U zabbix -d zabbix \
--     < scripts/lab_geo_inventory.sql

INSERT INTO host_inventory (hostid, inventory_mode, location,
                            location_lat, location_lon)
SELECT h.hostid, 0, 'Lab', v.lat, v.lon
FROM (VALUES
    ('fw-sim-08',     '-34.6030', '-58.3826'),
    ('router-sim-02', '-34.6034', '-58.3822'),
    ('core-sim-05',   '-34.6038', '-58.3818'),
    ('sw-sim-09',     '-34.6042', '-58.3814'),
    ('olt-sim-01',    '-34.6045', '-58.3810'),
    ('ap-sim-04',     '-34.6036', '-58.3808'),
    ('ap-sim-13',     '-34.6041', '-58.3803'),
    ('server-sim-03', '-34.6046', '-58.3822'),
    ('srv-sim-10',    '-34.6050', '-58.3826'),
    ('onu-sim-06',    '-34.6055', '-58.3830'),
    ('onu-sim-07',    '-34.6059', '-58.3834'),
    ('pbx-sim-11',    '-34.6048', '-58.3831'),
    ('ups-sim-12',    '-34.6052', '-58.3835')
) AS v(host, lat, lon)
JOIN hosts h ON h.host = v.host
ON CONFLICT (hostid) DO UPDATE
SET inventory_mode = 0, location = 'Lab',
    location_lat = EXCLUDED.location_lat,
    location_lon = EXCLUDED.location_lon;
