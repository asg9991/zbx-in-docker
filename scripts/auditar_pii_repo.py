#!/usr/bin/env python3
"""Auditoría read-only de datos de cliente en todo el historial de un repo.

Se corre EN el servidor del cliente, sobre su checkout. No modifica nada.

  python3 scripts/auditar_pii_repo.py
  python3 scripts/auditar_pii_repo.py --nombres nombres.txt

Sale 1 si encuentra algo, 0 si está limpio: sirve de gate antes y después de
sanitizar. Ver docs/migracion-repo-cliente.md.

Los patrones excluyen lo que ya es sintético (10.0.0.x, 172.28.x del lab,
*.ejemplo.com.ar, pppoe-suscriptor-N, pppoe-session-*), y las IPs se buscan con
lookarounds para no confundirlas con fragmentos de OID (1.3.6.1.2.1.10.7.2.1.19).
"""

import argparse
import re
import subprocess
import sys

IP = re.compile(r"(?<![\d.])(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
                r"|192\.168\.\d{1,3}\.\d{1,3}"
                r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(?!\d)(?!\.\d)")
DOMINIO = re.compile(r"(?i)\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com\.ar|net\.ar|coop)\b")
PPPOE = re.compile(r"(?i)pppoe-([a-z0-9_-]{3,})")
EMAIL = re.compile(r"(?i)\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b")

IP_OK = re.compile(r"^(10\.0\.0\.|172\.28\.)")
DOMINIO_OK = re.compile(r"(?i)^(?:[a-z0-9-]+\.)*(ejemplo|example)\.")
PPPOE_OK = re.compile(r"^(suscriptor|session|cliente|alguien|fallback|directo)")
# Unidades systemd (zbx-backup@host.timer) parecen emails y no lo son.
EMAIL_OK = re.compile(r"(?i)(^git@|@(example|ejemplo|localhost)\.|\.(service|timer|socket|target)$)")


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True,
                          check=False).stdout


def principal() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nombres", help="archivo con un nombre de cliente por línea")
    ap.add_argument("--top", type=int, default=3, help="muestras por categoría")
    args = ap.parse_args()

    raiz = git("rev-parse", "--show-toplevel").strip()
    if not raiz:
        print("no es un repo git")
        return 2

    commits = int(git("rev-list", "--all", "--count").strip() or 0)
    texto = git("log", "-p", "--all")
    # Emails del autor/committer: son metadata estándar, no contenido. Se
    # excluyen para que el gate no marque el propio repo por su autor.
    autores = {l.strip() for l in git("log", "--all", "--format=%ae%n%ce").splitlines() if "@" in l}

    print(f"== repo: {raiz}")
    print(f"== commits: {commits}\n")
    fallas = 0

    def revisar(etiqueta, patron, contenido, ignorar=None, grupo=0):
        nonlocal fallas
        vistos = {}
        for m in patron.finditer(contenido):
            valor = m.group(grupo)
            if ignorar and ignorar.search(valor):
                continue
            vistos.setdefault(valor, 0)
            vistos[valor] += 1
        if vistos:
            fallas = 1
            print(f"  FALLA {etiqueta:<26} {len(vistos)} distinto(s)")
            for v in sorted(vistos)[:args.top]:
                print(f"         · {v}")
        else:
            print(f"  ok    {etiqueta:<26} 0")

    revisar("IPs privadas (sin lab)", IP, texto, IP_OK)
    revisar("dominios .com.ar", DOMINIO, texto, DOMINIO_OK)
    revisar("suscriptores PPPoE", PPPOE, texto, PPPOE_OK, grupo=1)
    # Se ignoran: dominios de ejemplo, unidades systemd y los emails del
    # propio autor/committer (metadata, no contenido).
    ignorar_email = re.compile("(?i)(" + "|".join(
        [EMAIL_OK.pattern.replace("(?i)", "")] + [re.escape(a) for a in autores]) + ")")
    revisar("emails en contenido", EMAIL, texto, ignorar_email)

    if args.nombres:
        try:
            nombres = [l.strip() for l in open(args.nombres, encoding="utf-8") if l.strip()]
        except OSError as exc:
            print(f"  no se pudo leer {args.nombres}: {exc}")
            return 2
        for n in nombres:
            c = len(re.findall(re.escape(n), texto, flags=re.IGNORECASE))
            if c:
                fallas = 1
                print(f"  FALLA nombre '{n}': {c} ocurrencias")
        if not fallas:
            print(f"  ok    nombres del archivo ({len(nombres)})  0")

    print()
    print("resultado: CON HALLAZGOS" if fallas else "resultado: LIMPIO")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(principal())
