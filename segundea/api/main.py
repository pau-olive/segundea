"""python -m segundea api [--host 127.0.0.1] [--puerto 8740]  (o SEGUNDEA_API_HOST y SEGUNDEA_API_PUERTO / SEGUNDEA_PUERTO)"""
import argparse
import logging
import os

import uvicorn

from .. import config
from .app import crear_app


def main(args=None) -> None:
    p = argparse.ArgumentParser(prog="python -m segundea api", description="API HTTP y web de Segundea")
    p.add_argument("--host", default=os.environ.get("SEGUNDEA_API_HOST", "127.0.0.1"))
    p.add_argument("--puerto", type=int, default=int(os.environ.get("SEGUNDEA_API_PUERTO") or os.environ.get("SEGUNDEA_PUERTO") or "8740"))
    p.add_argument("--log", default="info")
    a = p.parse_args(args or [])
    logging.basicConfig(level=a.log.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not config.API_TOKEN.strip():
        logging.getLogger("segundea.api").error("SEGUNDEA_TOKEN vacío: la API rechazará todas las peticiones")
    uvicorn.run(crear_app(), host=a.host, port=a.puerto, log_level=a.log, proxy_headers=True,
                forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
