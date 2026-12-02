# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the Windows build of pyVideoTrans (Vietnamese edition).
#
# Builds one folder with two executables that share _internal/:
#   sp.exe   - the desktop GUI (no console window)
#   cli.exe  - the command line interface (also used by CI for the --selftest smoke test)
#
# Run from the repository root (see .github/workflows/build-windows-vi.yml):
#   uv run --no-sync pyinstaller packaging/windows/sp.spec --noconfirm --clean
# then run packaging/windows/assemble.ps1 to add the data folders and ffmpeg.
import sys

# The dependency graph (torch, transformers, sklearn, ...) is deep enough to hit the default limit
sys.setrecursionlimit(sys.getrecursionlimit() * 5)

from importlib import metadata
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).resolve().parent.parent
sys.path.insert(0, str(ROOT))

APP_NAME = "pyvideotrans-vi"

# Packages that are never needed by sp.exe / cli.exe (gradio is only used by webui.py).
EXCLUDES = ["gradio", "PyInstaller", "_pyinstaller_hooks_contrib", "pytest", "_pytest", "ruff", "pip", "tkinter"]

# Non-Python files that must not be duplicated as data (binaries are collected by hooks)
# or are only needed to compile extensions.
DATA_EXCLUDES = ["**/*.dll", "**/*.pyd", "**/*.so", "**/*.lib", "**/*.pdb", "**/*.exe",
                 "**/*.h", "**/*.hpp", "**/*.cuh", "**/*.c", "**/*.cpp", "**/*.pyc",
                 "**/__pycache__/**", "**/tests/**"]

# Packages whose code inspects its own source at runtime (torch.jit.script, inspect.getsource):
# keep the .py files next to the byte-code.
# transformers4576 (a renamed transformers 4.57 fork) builds its lazy import table by scanning
# the .py files on disk, like transformers itself; inflect uses typeguard, which reads source.
PY_SOURCE_PACKAGES = ["videotrans", "transformers4576", "inflect", "typeguard", "funasr", "f5_tts", "chatterbox", "omnivoice", "pyannote",
                      "speechbrain", "vocos", "x_transformers", "torchaudio", "librosa",
                      "s3tokenizer", "lightning", "lightning_fabric", "pytorch_lightning"]


def _top_level_packages():
    names = set()
    for dist in metadata.distributions():
        top = dist.read_text("top_level.txt")
        if top:
            names.update(top.split())
            continue
        for f in dist.files or []:
            parts = f.parts
            if len(parts) >= 2 and parts[1] == "__init__.py":
                names.add(parts[0])
    return {n for n in names if n.isidentifier() and n not in EXCLUDES}


datas = []
for pkg in sorted(_top_level_packages()):
    if pkg == "videotrans":
        continue
    try:
        datas += collect_data_files(pkg, excludes=DATA_EXCLUDES)
    except Exception as e:  # a top-level module, not a package, or broken metadata
        print(f"[spec] skip data of {pkg}: {e}")

# Many libraries (transformers, accelerate, tqdm, ...) check versions of other packages via metadata.
for dist in metadata.distributions():
    name = dist.metadata["Name"]
    if not name or name.lower() in {"gradio", "pyinstaller", "pytest", "ruff"}:
        continue
    try:
        datas += copy_metadata(name)
    except Exception as e:
        print(f"[spec] skip metadata of {name}: {e}")

# videotrans' own data also inside _internal for code that resolves paths from __file__.
datas += collect_data_files("videotrans", excludes=DATA_EXCLUDES)

# DLLs loaded with ctypes from the package folder, not linked as Python extensions.
binaries = []
for pkg in ["azure.cognitiveservices.speech"]:
    try:
        binaries += collect_dynamic_libs(pkg)
    except Exception as e:
        print(f"[spec] skip dynamic libs of {pkg}: {e}")

# wandb (imported by f5_tts' trainer) puts its vendored packages (wandb_gql, wandb_graphql, ...)
# on sys.path at runtime; make PyInstaller see them as normal top-level packages.
extra_paths = []
extra_hidden = []
try:
    import importlib.util as _ilu
    _wandb = _ilu.find_spec("wandb")
    if _wandb and _wandb.submodule_search_locations:
        _vendor = Path(list(_wandb.submodule_search_locations)[0]) / "vendor"
        for _d in sorted(_vendor.iterdir()) if _vendor.is_dir() else []:
            if not _d.is_dir():
                continue
            for _p in _d.iterdir():
                # only the renamed wandb_* packages: other vendor dirs (e.g. pygments) hold
                # loose modules such as token.py that would shadow the standard library
                if _p.is_dir() and (_p / "__init__.py").is_file() and _p.name.startswith("wandb_"):
                    extra_paths.append(str(_d))
                    for _f in _p.rglob("*.py"):
                        _rel = _f.relative_to(_d).with_suffix("")
                        _parts = list(_rel.parts)
                        if _parts[-1] == "__init__":
                            _parts = _parts[:-1]
                        if all(x.isidentifier() for x in _parts):
                            extra_hidden.append(".".join(_parts))
except Exception as e:
    print(f"[spec] wandb vendor scan failed: {e}")
print(f"[spec] wandb vendor modules: {len(extra_hidden)}")

# Channels are imported lazily by name (videotrans.get_class), so PyInstaller cannot see them.
hiddenimports = collect_submodules("videotrans", filter=lambda n: ".tests" not in n)
hiddenimports += ["tiktoken_ext", "tiktoken_ext.openai_public"] + extra_hidden

a = Analysis(
    [str(ROOT / "sp.py"), str(ROOT / "cli.py")],
    pathex=[str(ROOT)] + sorted(set(extra_paths)),
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=EXCLUDES,
    # videotrans as loose .py files (not inside the exes): an update of the app code then
    # replaces small files only, and the exes stay the same (see videotrans/util/updater.py)
    module_collection_mode={**{p: "pyz+py" for p in PY_SOURCE_PACKAGES}, "videotrans": "py"},
    noarchive=False,
)
pyz = PYZ(a.pure)

# a.scripts = runtime hooks + sp + cli; give each exe its own entry script.
scripts_sp = [s for s in a.scripts if s[0] != "cli"]
scripts_cli = [s for s in a.scripts if s[0] != "sp"]
icon = str(ROOT / "videotrans" / "styles" / "icon.ico")

exe_sp = EXE(pyz, scripts_sp, [], exclude_binaries=True, name="sp", console=False,
             icon=icon, upx=False, disable_windowed_traceback=False)
exe_cli = EXE(pyz, scripts_cli, [], exclude_binaries=True, name="cli", console=True,
              icon=icon, upx=False)

coll = COLLECT(exe_sp, exe_cli, a.binaries, a.datas, name=APP_NAME, upx=False)
