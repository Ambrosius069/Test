"""Command line interface for the IFC relocator.

Examples
--------
Show the location stored in a model::

    python -m ifc_relocator.cli read model.ifc

Relocate ``target.ifc`` so it matches ``reference.ifc``::

    python -m ifc_relocator.cli relocate target.ifc reference.ifc -o out.ifc
"""

from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

from . import core


def _cmd_read(args: argparse.Namespace) -> int:
    geo = core.read_georeference_from_path(args.model)
    print(geo.summary())
    return 0


def _cmd_relocate(args: argparse.Namespace) -> int:
    output = args.output
    if not output:
        base, ext = args.target.rsplit(".", 1) if "." in args.target else (args.target, "ifc")
        output = f"{base}_relocated.{ext}"

    result = core.relocate_file(
        args.target,
        args.reference,
        output,
        include_true_north=not args.no_true_north,
        include_crs=not args.no_crs,
    )
    for message in result.messages:
        print(message)
    print("\nRelocated model location:")
    print(result.after.summary())
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ifc_relocator",
        description="Relocate one IFC model to match the georeferencing of another.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_read = sub.add_parser("read", help="Print the location stored in a model.")
    p_read.add_argument("model", help="Path to the IFC model.")
    p_read.set_defaults(func=_cmd_read)

    p_rel = sub.add_parser(
        "relocate", help="Relocate TARGET so it matches REFERENCE."
    )
    p_rel.add_argument("target", help="Model to relocate (its location is changed).")
    p_rel.add_argument("reference", help="Model to read the location from.")
    p_rel.add_argument("-o", "--output", help="Output path (default: <target>_relocated.ifc).")
    p_rel.add_argument(
        "--no-true-north", action="store_true",
        help="Do not copy the reference's true north direction.",
    )
    p_rel.add_argument(
        "--no-crs", action="store_true",
        help="Do not copy the reference's projected CRS metadata.",
    )
    p_rel.set_defaults(func=_cmd_relocate)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
