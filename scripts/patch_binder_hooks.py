#!/usr/bin/env python3
"""Add the three OPLUS UX binder hook declarations to include/trace/hooks/binder.h.

Mirrors the built-in integration commit 8840355ac (Sailboat android13-5.15.194).
Idempotent, and fails loudly when the target header lacks the documented anchors.
"""
from __future__ import annotations

import sys
from pathlib import Path

FWD_ANCHOR = "struct binder_buffer;\n"
FWD_BLOCK = "struct binder_buffer;\nstruct rb_node;\n"

HOOKS_ANCHOR = "#endif /* _TRACE_HOOK_BINDER_H */\n"
HOOKS_BLOCK = (
    "DECLARE_HOOK(android_vh_binder_find_desc,\n"
    "\tTP_PROTO(struct binder_proc *proc, uint32_t *ref_desc,\n"
    "\t\tstruct rb_node *nd_desc, bool *loop),\n"
    "\tTP_ARGS(proc, ref_desc, nd_desc, loop));\n"
    "DECLARE_HOOK(android_vh_binder_set_desc_bit,\n"
    "\tTP_PROTO(struct binder_proc *proc, uint32_t ref_desc),\n"
    "\tTP_ARGS(proc, ref_desc));\n"
    "DECLARE_HOOK(android_vh_binder_desc_init,\n"
    "\tTP_PROTO(struct binder_proc *proc),\n"
    "\tTP_ARGS(proc));\n"
    "\n"
    + HOOKS_ANCHOR
)


def replace_once(text: str, anchor: str, block: str, path: Path, what: str) -> str:
    count = text.count(anchor)
    if count != 1:
        raise SystemExit(
            f"{what}: expected exactly one anchor in {path}, found {count}"
        )
    return text.replace(anchor, block, 1)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: patch_binder_hooks.py <binder.h>", file=sys.stderr)
        return 1

    path = Path(sys.argv[1])
    if not path.is_file():
        print(f"file not found: {path}", file=sys.stderr)
        return 1

    text = path.read_text()
    updated = text

    if "\nstruct rb_node;\n" not in updated:
        updated = replace_once(
            updated, FWD_ANCHOR, FWD_BLOCK, path, "struct rb_node forward declaration"
        )

    if "android_vh_binder_find_desc" not in updated:
        updated = replace_once(
            updated, HOOKS_ANCHOR, HOOKS_BLOCK, path, "hook declarations"
        )

    if updated != text:
        path.write_text(updated)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
