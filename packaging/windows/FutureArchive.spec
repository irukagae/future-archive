from pathlib import Path
import sys

from PyInstaller.utils.hooks import copy_metadata


root = Path(SPECPATH).parents[1]
data = [(str(root / "data" / "templates"), "data/templates"),
        (str(Path(sys.base_prefix) / "LICENSE.txt"), "licenses/python")]
for package in ("PyQt6", "PyQt6-Qt6", "PyQt6-sip", "psutil", "pynput", "six", "pywin32"):
    data.extend(copy_metadata(package))

analysis = Analysis(
    [str(root / "packaging/windows/launcher.py")],
    pathex=[str(root)],
    binaries=[],
    datas=data,
    hiddenimports=["pynput.keyboard._win32", "pynput.mouse._win32"],
)
archive = PYZ(analysis.pure)
exe = EXE(archive, analysis.scripts, [], exclude_binaries=True,
          name="FutureArchive", console=False, upx=False)
bundle = COLLECT(exe, analysis.binaries, analysis.datas, name="FutureArchive", upx=False)
