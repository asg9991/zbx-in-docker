"""Invariantes estáticos de la capa de observabilidad.

No necesita el stack levantado (salvo el bloque de compose, que usa `docker
compose config`). Lo corre `scripts/check_all.sh`.

    python3 -m unittest tests.test_observabilidad -v
"""

import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLIENTE = ROOT / "docker/observability/grafana/dashboards/Cliente"
PROHIBIDO = [re.compile(p) for p in (r"\$grupo", r"Lab/Simulados", r"172\.28\.")]

SERVICIOS = ("rsyslog", "rsyslog-retention", "loki", "alloy", "grafana")


def a_bytes(valor):
    """compose config puede devolver bytes (int) o el literal ("512m")."""
    if isinstance(valor, int):
        return valor
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kmg]?)i?b?\s*", str(valor).lower())
    if not m:
        raise ValueError(f"tamaño no reconocido: {valor!r}")
    num, unidad = float(m.group(1)), m.group(2)
    return int(num * {"": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}[unidad])


def targets(paneles):
    for p in paneles:
        yield from p.get("targets", [])
        yield from targets(p.get("panels", []))


class DashboardsDeCliente(unittest.TestCase):
    def test_sin_valores_de_sitio(self):
        for f in sorted(CLIENTE.glob("*.json")):
            texto = f.read_text()
            for rx in PROHIBIDO:
                self.assertIsNone(rx.search(texto),
                                  f"{f.name} contiene {rx.pattern}")

    def test_capacidades_es_generico(self):
        d = json.loads((CLIENTE / "capacidades.json").read_text())
        self.assertEqual(d["templating"]["list"], [])
        filtros = {t["group"]["filter"] for t in targets(d["panels"])
                   if isinstance(t.get("group"), dict)}
        self.assertEqual(filtros, {"/.*/"})


class LimitesDeMemoria(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("docker"):
            raise unittest.SkipTest("docker no disponible")

    def config(self):
        # Proyecto temporal: compose exige un .env (los servicios lo declaran
        # con env_file) y el repo no versiona secretos. Con valores dummy el
        # test corre en cualquier clone, sin el .env del sitio.
        with tempfile.TemporaryDirectory() as tmp:
            pathlib.Path(tmp, ".env").write_text(
                "GF_ADMIN_PASSWORD=dummy\nTZ=UTC\nPOSTGRES_DB=zabbix\n"
                "POSTGRES_USER=zabbix\nPOSTGRES_PASSWORD=dummy\n")
            out = subprocess.check_output(
                ["docker", "compose", "--project-directory", tmp,
                 "-f", str(ROOT / "docker/docker-compose.yml"),
                 "-f", str(ROOT / "docker/docker-compose.observability.yml"),
                 "--profile", "observability", "config", "--format", "json"],
                text=True, stderr=subprocess.DEVNULL)
        return json.loads(out)["services"]

    def test_todos_tienen_mem_limit(self):
        svc = self.config()
        for n in SERVICIOS:
            self.assertTrue(svc.get(n, {}).get("mem_limit"),
                            f"{n} sin mem_limit")

    def test_gomemlimit_por_debajo_del_tope(self):
        svc = self.config()
        self.assertEqual(svc["loki"]["environment"]["GOMEMLIMIT"], "400MiB")
        ratio = 400 * 1024 * 1024 / a_bytes(svc["loki"]["mem_limit"])
        self.assertTrue(0.5 <= ratio <= 0.9, f"ratio inseguro: {ratio:.2f}")


class MedirVolumenArgumentos(unittest.TestCase):
    def rc(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "scripts/medir_volumen.py"), *args],
                              capture_output=True).returncode

    def test_rechaza_dias_invalido(self):
        self.assertEqual(self.rc("--dias", "0"), 2)
        self.assertEqual(self.rc("--dias", "abc"), 2)

    def test_rechaza_factor_invalido(self):
        self.assertEqual(self.rc("--factor", "-1"), 2)
        self.assertEqual(self.rc("--factor", "0"), 2)


if __name__ == "__main__":
    unittest.main()
