#!/usr/bin/env python3
"""Wire drivers/oplus into drivers/Kconfig and drivers/Makefile.

Idempotent: re-running leaves an already-wired tree untouched.
"""
from __future__ import annotations

import sys
from pathlib import Path

KCONFIG_LINE = 'source "drivers/oplus/Kconfig"'
MAKEFILE_LINE = "obj-y += oplus/"


def wire_kconfig(path: Path) -> bool:
    text = path.read_text()
    if KCONFIG_LINE in text:
        return False

    lines = text.splitlines(keepends=True)
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].strip() == "endmenu":
            indent = lines[index][: len(lines[index]) - len(lines[index].lstrip())]
            lines.insert(index, f"{indent}{KCONFIG_LINE}\n")
            path.write_text("".join(lines))
            return True

    if text and not text.endswith("\n"):
        text += "\n"
    path.write_text(text + KCONFIG_LINE + "\n")
    return True


def wire_makefile(path: Path) -> bool:
    text = path.read_text()
    if MAKEFILE_LINE in text:
        return False

    if text and not text.endswith("\n"):
        text += "\n"
    path.write_text(text + MAKEFILE_LINE + "\n")
    return True


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: wire_drivers_tree.py <drivers/Kconfig> <drivers/Makefile>", file=sys.stderr)
        return 1

    kconfig = Path(sys.argv[1])
    makefile = Path(sys.argv[2])
    for path in (kconfig, makefile):
        if not path.is_file():
            print(f"file not found: {path}", file=sys.stderr)
            return 1

    wire_kconfig(kconfig)
    wire_makefile(makefile)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
