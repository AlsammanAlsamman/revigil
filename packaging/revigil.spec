# PyInstaller spec: pyinstaller packaging/revigil.spec  ->  dist/Revigil/Revigil.exe
# One folder (not one file): it starts fast and antivirus tools are less suspicious of it.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent
PKG = ROOT / "src" / "revigil"

a = Analysis(
    [str(ROOT / "packaging" / "revigil_entry.py")],
    pathex=[str(ROOT / "src")],
    datas=[(str(PKG / "web"), "revigil/web"), (str(PKG / "assets"), "revigil/assets"),
           (str(PKG / "data"), "revigil/data")] + collect_data_files("docx") + collect_data_files("pptx"),
    hiddenimports=["pystray._win32", "keyring.backends.Windows", "win32timezone",
                   "revigil.cloud_claude", "revigil.cloud_openai", "anthropic", "openai"],   # loaded on demand
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "pandas", "torch", "tensorflow", "sqlalchemy"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Revigil", icon=str(PKG / "assets" / "revigil.ico"),
          console=False, version=None)
# the same program with a console, for terminal use: revigil-cli check <id>, revigil-cli ai models, ...
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="revigil-cli", icon=str(PKG / "assets" / "revigil.ico"),
          console=True, version=None)
coll = COLLECT(exe, cli, a.binaries, a.datas, name="Revigil")
