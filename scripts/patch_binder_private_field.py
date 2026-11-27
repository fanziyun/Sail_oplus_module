#!/usr/bin/env python3
"""Add a private per-transaction u64 to struct binder_transaction.

The ROM's prebuilt millet/binder vendor stack also uses
binder_transaction.android_vendor_data1.  Giving OPLUS its own field keeps the
UX binder state fully functional without touching (or freeing) vendor objects.

The field is appended at the very end of the struct, so no existing field
offset changes for prebuilt modules.
"""
from __future__ import annotations

import sys
from pathlib import Path

ANCHOR = "\tANDROID_VENDOR_DATA(1);\n};\n"
BLOCK = (
    "\tANDROID_VENDOR_DATA(1);\n"
    "\t/* OPLUS UX private per-transaction state (not shared with vendor modules) */\n"
    "\tu64 oplus_binder_data;\n"
    "};\n"
)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: patch_binder_private_field.py <binder_internal.h>", file=sys.stderr)
        return 1

    path = Path(sys.argv[1])
    if not path.is_file():
        print(f"file not found: {path}", file=sys.stderr)
        return 1

    text = path.read_text()
    if "oplus_binder_data" in text:
        return 0

    count = text.count(ANCHOR)
    if count != 1:
        raise SystemExit(
            f"binder_transaction anchor: expected exactly one in {path}, found {count}"
        )

    path.write_text(text.replace(ANCHOR, BLOCK, 1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
