# Arma OverlayApps.exe. Desde la carpeta del proyecto:
#   pip install -r empaquetar/requisitos.txt
#   pyinstaller empaquetar/OverlayApps.spec
import json
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct,
    VSVersionInfo,
)

PROYECTO = Path(SPECPATH).parent
ICONO = str(PROYECTO / "icono.ico")
datos = [(ICONO, ".")]

# Los pone publicar.yml. Sin ellos sale un .exe que no se actualiza solo.
numero = int(os.environ.get("NUMERO_DE_VERSION", 0))
if numero:
    publicacion = Path(workpath) / "publicacion.json"
    publicacion.parent.mkdir(parents=True, exist_ok=True)
    publicacion.write_text(
        json.dumps({"numero": numero, "novedades": os.environ["NOVEDADES"]}), "utf-8"
    )
    datos.append((str(publicacion), "."))

a = Analysis(
    [str(PROYECTO / "main.py")],
    pathex=[str(PROYECTO)],
    datas=datos,
    hiddenimports=collect_submodules("winrt"),
)
exe = EXE(
    PYZ(a.pure),
    a.scripts,
    a.binaries,
    a.datas,
    name="OverlayApps",
    console=False,
    upx=False,
    icon=ICONO,
    version=VSVersionInfo(
        ffi=FixedFileInfo(filevers=(numero, 0, 0, 0), prodvers=(numero, 0, 0, 0)),
        kids=[
            StringFileInfo([StringTable("0C0A04B0", [
                StringStruct("FileDescription", "Overlay Apps"),
                StringStruct("FileVersion", str(numero)),
                StringStruct("InternalName", "OverlayApps"),
                StringStruct("OriginalFilename", "OverlayApps.exe"),
                StringStruct("ProductName", "Overlay Apps"),
                StringStruct("ProductVersion", str(numero)),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x0C0A, 1200])]),
        ],
    ),
)
