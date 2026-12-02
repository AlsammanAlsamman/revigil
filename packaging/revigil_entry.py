"""Entry point of the Windows program (PyInstaller)."""
import sys

from revigil.cli import main

if __name__ == "__main__":
    sys.exit(main())
