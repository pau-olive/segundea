"""Ejecuta la batería de pruebas: cada fichero tests/test_*.py contra su propia base de pruebas, recién creada.

    python scripts/pruebas.py [test_mercado ...]

Usa el servidor de DATABASE_URL (el de docker compose) y crea/borra bases `segundea_<modulo>_test`.
Nunca toca la base de DATABASE_URL en sí. Sale con código 1 si falla algún fichero.
"""
import os
import subprocess
import sys
from pathlib import Path

import psycopg

RAIZ = Path(__file__).resolve().parent.parent


def main() -> None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        from dotenv import load_dotenv
        load_dotenv(RAIZ / ".env")
        url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Falta DATABASE_URL (copia .env.example a .env)")
    servidor = url.rsplit("/", 1)[0]
    pedidos = set(sys.argv[1:])
    ficheros = sorted(f for f in (RAIZ / "tests").glob("test_*.py") if not pedidos or f.stem in pedidos)
    fallos = []
    for f in ficheros:
        base = "segundea_" + f.stem.removeprefix("test_") + "_test"
        with psycopg.connect(servidor + "/postgres", autocommit=True) as c:
            c.execute(f'drop database if exists "{base}" with (force)')
            c.execute(f'create database "{base}"')
        env = {**os.environ, "DATABASE_URL": f"{servidor}/{base}", "PYTHONPATH": str(RAIZ),
               "SEGUNDEA_DEMO": "", "SEGUNDEA_TOKEN": ""}
        subprocess.run([sys.executable, "-m", "segundea", "migrar"], env=env, cwd=RAIZ, check=True,
                       stdout=subprocess.DEVNULL)
        print(f"== {f.name}  ({base})", flush=True)
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(f)], env=env, cwd=RAIZ)
        if r.returncode not in (0, 5):
            fallos.append(f.name)
        with psycopg.connect(servidor + "/postgres", autocommit=True) as c:
            c.execute(f'drop database if exists "{base}" with (force)')
    print("\nFicheros con fallos:", ", ".join(fallos) if fallos else "ninguno")
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
