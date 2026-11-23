"""Punto de entrada de `CerenGEST.exe` (P16). Lo empaqueta `empaquetado/construir.py`."""

import sys

from cerengest.web.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
