"""KiCad 11 headless environment bootstrap and kipy session manager.

Solves a key headless KiCad 11 pitfall: `kicad-cli api-server` does not prompt to
initialize global `sym-lib-table` / `fp-lib-table` files, so `load_all_libraries()`
silently loads 0 libraries unless those tables and `KICAD11_*_DIR` variables exist.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

CANDIDATE_ROOTS = [
    Path("/opt/data/tools/kicad-11.0.0-rc1/squashfs-root"),
    Path.home() / ".hermes/tools/kicad-11.0.0-rc1/squashfs-root",
]

CANDIDATE_FASTROUTE_SCRIPTS = [
    Path("/opt/data/tools/fastroute-kicad11/fastroute_kicad11.py"),
    Path.home() / ".hermes/tools/fastroute-kicad11/fastroute_kicad11.py",
]


@dataclass(frozen=True)
class KiCad11Paths:
    kicad_cli: Path
    share_dir: Path
    symbols_dir: Path
    footprints_dir: Path
    template_dir: Path
    fastroute_script: Path | None


def find_kicad11_paths() -> KiCad11Paths:
    """Locate the extracted KiCad 11 CLI and standard symbol/footprint trees."""
    env_cli = os.environ.get("KICAD11_CLI") or os.environ.get("KICAD_CLI")
    roots: list[Path] = []
    if env_cli:
        p = Path(env_cli).expanduser().resolve()
        # Typical layout: <root>/usr/bin/kicad-cli
        if p.is_file():
            roots.append(p.parent.parent.parent)
            roots.append(p.parent.parent)
    roots.extend(CANDIDATE_ROOTS)

    fastroute_script = None
    for fr in CANDIDATE_FASTROUTE_SCRIPTS:
        if fr.is_file():
            fastroute_script = fr
            break

    for root in roots:
        cli = root / "usr/bin/kicad-cli"
        if not cli.is_file():
            cli = root / "bin/kicad-cli"
        share = root / "share/kicad"
        if not share.is_dir():
            share = root / "usr/share/kicad"
        if cli.is_file() and (share / "symbols").is_dir():
            return KiCad11Paths(
                kicad_cli=cli,
                share_dir=share,
                symbols_dir=share / "symbols",
                footprints_dir=share / "footprints",
                template_dir=share / "template",
                fastroute_script=fastroute_script,
            )

    raise FileNotFoundError(
        "KiCad 11 installation not found. Set KICAD11_CLI or install under "
        "/opt/data/tools/kicad-11.0.0-rc1/squashfs-root."
    )


def ensure_kicad11_env(
    isolated_config: bool = False,
    config_root: str | Path | None = None,
) -> tuple[KiCad11Paths, Path]:
    """Ensure KiCad 11 env vars and global sym-lib-table / fp-lib-table exist.

    Returns ``(paths, xdg_config_home)``.
    """
    paths = find_kicad11_paths()

    if config_root is not None:
        xdg = Path(config_root).expanduser().resolve()
    elif isolated_config:
        xdg = Path(tempfile.mkdtemp(prefix="kicad11-cfg-"))
    else:
        xdg = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))

    cfg11 = xdg / "kicad" / "11.0"
    cfg11.mkdir(parents=True, exist_ok=True)

    for table in ("sym-lib-table", "fp-lib-table"):
        dst = cfg11 / table
        src = paths.template_dir / table
        if not dst.is_file() and src.is_file():
            shutil.copy2(src, dst)

    os.environ["XDG_CONFIG_HOME"] = str(xdg)
    os.environ["KICAD_CLI"] = str(paths.kicad_cli)
    os.environ["KICAD11_CLI"] = str(paths.kicad_cli)
    os.environ["KICAD11_SYMBOL_DIR"] = str(paths.symbols_dir)
    os.environ["KICAD11_FOOTPRINT_DIR"] = str(paths.footprints_dir)
    os.environ["KICAD11_SYMBOLS"] = str(paths.symbols_dir)
    # Keep 3D model dir defined so KiCad never warns on unset template vars
    models_dir = paths.share_dir / "3dmodels"
    if models_dir.is_dir():
        os.environ.setdefault("KICAD11_3DMODEL_DIR", str(models_dir))

    return paths, xdg


@contextmanager
def open_kicad(
    file_path: str | Path | None = None,
    *,
    load_libs: bool = True,
    timeout_ms: int = 30000,
    lib_timeout_s: float = 60.0,
    isolated_config: bool = False,
) -> Iterator[tuple["KiCad", KiCad11Paths]]:
    """Context manager that boots headless `kicad-cli api-server` with libraries ready."""
    from kipy import KiCad
    from kipy.proto.common.types.library_types_pb2 import LibraryLoadStatus

    paths, xdg = ensure_kicad11_env(isolated_config=isolated_config)
    fp_str = str(Path(file_path).resolve()) if file_path is not None else None

    try:
        with KiCad(
            headless=True,
            kicad_cli_path=str(paths.kicad_cli),
            file_path=fp_str,
            timeout_ms=timeout_ms,
        ) as kc:
            if load_libs:
                kc.load_all_libraries()
                statuses = kc.wait_for_libraries(timeout_s=lib_timeout_s)
                loaded = sum(1 for s in statuses if s.status == LibraryLoadStatus.LLS_LOADED)
                if loaded == 0:
                    raise RuntimeError(
                        f"KiCad 11 loaded 0/{len(statuses)} libraries "
                        f"(XDG_CONFIG_HOME={xdg}, KICAD11_SYMBOL_DIR={paths.symbols_dir})"
                    )
            yield kc, paths
    finally:
        if isolated_config:
            shutil.rmtree(xdg, ignore_errors=True)
