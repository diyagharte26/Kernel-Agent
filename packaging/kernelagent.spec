# PyInstaller spec for the standalone KernelAgent binary (Windows, Linux, macOS).
#   pip install -r backend/requirements.txt pyinstaller
#   (cd frontend && npm ci && npm run build)        # only when frontend/dist is missing or outdated
#   pyinstaller packaging/kernelagent.spec --noconfirm
# The result is dist/kernelagent (dist/kernelagent.exe on Windows): one file with the server, the CLI, the web UI,
# the built-in skills and the built-in role profiles. With KERNELAGENT_ONEDIR=1 it is a folder instead,
# dist/kernelagent/, as the Linux packages ship it (packaging/linux/build.sh).
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
BACKEND = ROOT / "backend"

datas = [
    (str(BACKEND / "skills"), "skills"),
    (str(BACKEND / "profiles"), "profiles"),
    (str(ROOT / "frontend" / "dist"), "ui"),
    (str(BACKEND / "kernelagent" / "kb" / "sources.yaml"), "kernelagent/kb"),
]
datas += collect_data_files("fpdf")          # fonts for PDF reports
datas += collect_data_files("tzdata")        # time zones for scheduled tasks on Windows

hiddenimports = (collect_submodules("uvicorn") + collect_submodules("kernelagent") + collect_submodules("rich")
                 + ["tzdata"])

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(BACKEND)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "IPython", "matplotlib", "numpy"],
    noarchive=False,
)
pyz = PYZ(a.pure)
if os.environ.get("KERNELAGENT_ONEDIR"):
    # A folder: dist/kernelagent/kernelagent next to its libraries in _internal/. The Linux packages use it: nothing
    # is unpacked at start, so it also runs on hosts that mount /tmp noexec, and it starts faster.
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="kernelagent", console=True, upx=False, strip=False)
    coll = COLLECT(exe, a.binaries, a.datas, name="kernelagent", upx=False, strip=False)
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="kernelagent",
        console=True,
        upx=False,
        strip=False,
    )
