"""Punto de entrada de `CerenGEST-instalar-<versión>.exe` (P16). Trae dentro `CerenGEST.zip`, el programa."""

import sys
from pathlib import Path

from cerengest import instalacion

if __name__ == "__main__":
    dentro = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    sys.exit(instalacion.principal_instalador(dentro / "CerenGEST.zip", sys.argv[1:]))
