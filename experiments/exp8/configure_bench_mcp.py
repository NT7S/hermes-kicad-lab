#!/usr/bin/env python3
"""Idempotently wire or remove the `kicad11` stdio MCP server in a Hermes config.yaml.

Usage:
  configure_bench_mcp.py enable  /path/to/config.yaml [--pythonpath /opt/data/skills/kicad/helpers]
  configure_bench_mcp.py disable /path/to/config.yaml
"""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

MCP_BLOCK = """  kicad11:
    command: /opt/data/venvs/kicad11/bin/python
    args:
      - -m
      - kicad11_kit.mcp_server
    env:
      PYTHONPATH: {pythonpath}
    enabled: true
"""


def enable(cfg_path: Path, pythonpath: str) -> None:
    text = cfg_path.read_text(encoding="utf-8")
    bak = cfg_path.with_suffix(".yaml.bak-before-kicad11-mcp")
    if not bak.exists():
        shutil.copy2(cfg_path, bak)

    block = MCP_BLOCK.format(pythonpath=pythonpath)

    # Remove existing kicad11 block if present so re-runs are idempotent
    text = re.sub(
        r"(?m)^  kicad11:\n(?:    .*\n)*",
        "",
        text,
    )

    if re.search(r"(?m)^mcp_servers:\s*\{\s*\}\s*$", text):
        text = re.sub(r"(?m)^mcp_servers:\s*\{\s*\}\s*$", "mcp_servers:\n" + block.rstrip("\n"), text, count=1)
    elif re.search(r"(?m)^mcp_servers:\s*$", text):
        text = re.sub(r"(?m)^mcp_servers:\s*$", "mcp_servers:\n" + block.rstrip("\n"), text, count=1)
    else:
        if not text.endswith("\n"):
            text += "\n"
        text += "\nmcp_servers:\n" + block

    cfg_path.write_text(text, encoding="utf-8")


def disable(cfg_path: Path) -> None:
    text = cfg_path.read_text(encoding="utf-8")
    text = re.sub(r"(?m)^  kicad11:\n(?:    .*\n)*", "", text)
    # If mcp_servers is now empty before the next top-level key or EOF, turn back into {}
    text = re.sub(r"(?m)^mcp_servers:\n(?=[A-Za-z_#]|\Z)", "mcp_servers: {}\n", text)
    cfg_path.write_text(text, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["enable", "disable"])
    ap.add_argument("config")
    ap.add_argument("--pythonpath", default="/opt/data/skills/kicad/helpers")
    args = ap.parse_args()
    p = Path(args.config).resolve()
    if args.action == "enable":
        enable(p, args.pythonpath)
        print(f"Enabled mcp_servers.kicad11 in {p}")
    else:
        disable(p)
        print(f"Disabled mcp_servers.kicad11 in {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
