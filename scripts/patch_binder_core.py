#!/usr/bin/env python3
"""Inject the three OPLUS UX vendor hook call sites into drivers/android/binder.c.

Mirrors the built-in integration commit 8840355ac (Sailboat android13-5.15.194).
Idempotent, and fails loudly when the target tree does not provide the documented
anchors instead of silently shipping an unpatched binder.
"""
from __future__ import annotations

import sys
from pathlib import Path

DECL_ANCHOR = (
    "\tstruct rb_node *parent = NULL;\n"
    "\tstruct binder_ref *ref;\n"
    "\tstruct rb_node *n;\n"
)
DECL_BLOCK = (
    "\tstruct rb_node *parent = NULL;\n"
    "\tstruct binder_ref *ref;\n"
    "\tstruct rb_node *n;\n"
    "\tbool create_desc = true;\n"
)

DESC_ANCHOR = (
    "\tnew_ref->data.desc = (node == context->binder_context_mgr_node) ? 0 : 1;\n"
)
DESC_BLOCK = (
    DESC_ANCHOR
    + "\ttrace_android_vh_binder_find_desc(proc, &new_ref->data.desc,\n"
    + "\t\t&new_ref->rb_node_desc, &create_desc);\n"
    + "\tif (!create_desc)\n"
    + "\t\tgoto skip_create_desc;\n"
    + "\n"
)

LABEL_ANCHOR = (
    "\trb_link_node(&new_ref->rb_node_desc, parent, p);\n"
    "\trb_insert_color(&new_ref->rb_node_desc, &proc->refs_by_desc);\n"
    "\n"
    "\tbinder_node_lock(node);\n"
)
LABEL_BLOCK = (
    "\trb_link_node(&new_ref->rb_node_desc, parent, p);\n"
    "\trb_insert_color(&new_ref->rb_node_desc, &proc->refs_by_desc);\n"
    "\n"
    "skip_create_desc:\n"
    "\tbinder_node_lock(node);\n"
)

CLEANUP_ANCHOR = (
    "\trb_erase(&ref->rb_node_desc, &ref->proc->refs_by_desc);\n"
    "\trb_erase(&ref->rb_node_node, &ref->proc->refs_by_node);\n"
    "\n"
    "\tbinder_node_inner_lock(ref->node);\n"
)
CLEANUP_BLOCK = (
    "\trb_erase(&ref->rb_node_desc, &ref->proc->refs_by_desc);\n"
    "\trb_erase(&ref->rb_node_node, &ref->proc->refs_by_node);\n"
    "\ttrace_android_vh_binder_set_desc_bit(ref->proc, ref->data.desc);\n"
    "\n"
    "\tbinder_node_inner_lock(ref->node);\n"
)

OPEN_ANCHOR = (
    "\tINIT_LIST_HEAD(&proc->waiting_threads);\n"
    "\tfilp->private_data = proc;\n"
    "\n"
    "\tmutex_lock(&binder_procs_lock);\n"
)
OPEN_BLOCK = (
    "\tINIT_LIST_HEAD(&proc->waiting_threads);\n"
    "\tfilp->private_data = proc;\n"
    "\ttrace_android_vh_binder_desc_init(proc);\n"
    "\n"
    "\tmutex_lock(&binder_procs_lock);\n"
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
        print("usage: patch_binder_core.py <binder.c>", file=sys.stderr)
        return 1

    path = Path(sys.argv[1])
    if not path.is_file():
        print(f"file not found: {path}", file=sys.stderr)
        return 1

    text = path.read_text()
    updated = text

    if "bool create_desc = true;" not in updated:
        updated = replace_once(
            updated, DECL_ANCHOR, DECL_BLOCK, path, "create_desc declaration"
        )

    if "trace_android_vh_binder_find_desc" not in updated:
        updated = replace_once(
            updated, DESC_ANCHOR, DESC_BLOCK, path, "find_desc hook call"
        )

    if "skip_create_desc:" not in updated:
        updated = replace_once(
            updated, LABEL_ANCHOR, LABEL_BLOCK, path, "skip_create_desc label"
        )

    if "trace_android_vh_binder_set_desc_bit" not in updated:
        updated = replace_once(
            updated, CLEANUP_ANCHOR, CLEANUP_BLOCK, path, "set_desc_bit hook call"
        )

    if "trace_android_vh_binder_desc_init" not in updated:
        updated = replace_once(
            updated, OPEN_ANCHOR, OPEN_BLOCK, path, "desc_init hook call"
        )

    if updated != text:
        path.write_text(updated)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
