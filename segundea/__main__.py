"""Punto de entrada único:  python -m segundea <comando>

  radar        busca anuncios nuevos y hace el seguimiento        (segundea.radar)
  motor        normaliza, calcula precios/ventas y oportunidades  (segundea.motor)
  tareas       ejecuta la cola de botones (actualizar/tasar)      (segundea.tareas)
  avisos       envía avisos y vigila la salud                     (segundea.avisos)
  negociador   lleva las negociaciones                           (segundea.negociador)
  api          servidor web/API                                   (segundea.api)
  migrar       aplica db/schema.sql + db/migraciones
  demo         siembra una base de demo con anuncios inventados (BORRA datos)
"""
import importlib
import sys

COMANDOS = {
    "radar": "segundea.radar.main",
    "motor": "segundea.motor",
    "tareas": "segundea.tareas",
    "avisos": "segundea.avisos.main",
    "negociador": "segundea.negociador.main",
    "api": "segundea.api.main",
    "migrar": "segundea.migrar",
    "demo": "segundea.demo",
}


# Procesos que hablan con la plataforma real: no arrancan en modo demo.
SIN_DEMO = {"radar", "negociador"}


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in COMANDOS:
        print(__doc__)
        sys.exit(1)
    from . import config
    if config.DEMO and sys.argv[1] in SIN_DEMO:
        print(f"Modo demo (SEGUNDEA_DEMO=1): «{sys.argv[1]}» habla con Wallapop y no se arranca. "
              "En la demo basta con «api» y «tareas».")
        sys.exit(0)
    mod = importlib.import_module(COMANDOS[sys.argv[1]])
    mod.main(sys.argv[2:])


if __name__ == "__main__":
    main()
