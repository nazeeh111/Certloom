"""Command-line verification and explicit artifact export."""

import argparse
import json
import sys

from . import __version__
from .artifact import read_certificate, verify_bundle, write_bundle
from .assessment import assess
from .engine import VerificationError, load_document, verify_text
from .producer import reweight_sparse_certificate
from .publication import fresh_output
from .site import build


def _terms(specs):
    terms = {}
    for spec in specs:
        index, separator, coefficient = spec.partition(":")
        if not index.isascii() or not index.isdecimal() or len(index) > 4:
            raise VerificationError("Use --term INDEX or --term INDEX:COEFFICIENT.")
        key = int(index)
        if key in terms:
            raise VerificationError("Combine repeated indices into one coefficient.")
        terms[key] = coefficient if separator else "1"
    return terms


def _single(values, option):
    if len(values) != 1 or not values[0]:
        raise VerificationError(f"Supply exactly one nonempty {option} value.")
    return values[0]


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="certloom",
        description="Numerical answers with independently checkable error bounds.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    verify = commands.add_parser("verify", help="Recompute an exact stored-system certificate")
    verify.add_argument("certificate")
    verify.add_argument(
        "--out", action="append", help="Write a separate JSON result; existing files refuse"
    )
    query = commands.add_parser(
        "assess",
        help="Test your own strict threshold for a component or signed sum",
        description="Recheck a JSON certificate or proof ZIP before assessing your exact decimal threshold.",
        epilog=(
            "Try certloom assess proof.zip --term 19 --term 399:-1 --above 0.8. "
            "Exit 0 above, 1 not_above, 2 invalid, 3 not_certified, 4 undecidable."
        ),
    )
    query.add_argument("proof", help="Certificate JSON or .zip proof bundle")
    query.add_argument(
        "--bundle", action="store_true", help="Read a ZIP even without a .zip suffix"
    )
    query.add_argument(
        "--term",
        action="append",
        required=True,
        metavar="INDEX[:COEFFICIENT]",
        help="Zero-based component and optional exact decimal weight (default 1). Repeat as needed.",
    )
    query.add_argument(
        "--above", action="append", required=True, metavar="DECIMAL", help="Strict lower threshold"
    )
    query.add_argument("--out", action="append", help="Write the assessment to a new JSON file")
    bundle = commands.add_parser(
        "bundle", help="Export input, result and standalone Python checker"
    )
    bundle.add_argument("certificate")
    bundle.add_argument("--out", action="append", required=True)
    bundle_verify = commands.add_parser(
        "verify-bundle", help="Check a bundle using the installed trusted engine"
    )
    bundle_verify.add_argument("bundle")
    reweight = commands.add_parser(
        "reweight", help="Find certified weights for a sparse certificate"
    )
    reweight.add_argument("certificate")
    reweight.add_argument("--out", action="append", required=True, help="Write a new certificate")
    site = commands.add_parser("build-site", help="Build a static browser lab into a new directory")
    site.add_argument("--out", action="append", required=True)
    args = parser.parse_args(argv)
    try:
        if getattr(args, "out", None) is not None:
            args.out = _single(args.out, "--out")
        if args.command == "build-site":
            result = build(args.out)
            print(json.dumps({"out": args.out, "files": len(result["files"])}))
        elif args.command == "reweight":
            candidate = reweight_sparse_certificate(
                load_document(read_certificate(args.certificate))
            )
            text = json.dumps(candidate, separators=(",", ":"))
            with fresh_output(args.out) as stream:
                stream.write(text.encode("utf-8"))
            print(json.dumps({"status": "certified", "out": args.out}))
        elif args.command == "bundle":
            print(json.dumps(write_bundle(read_certificate(args.certificate), args.out)))
        else:
            if args.command == "assess":
                result = assess(
                    args.proof,
                    _terms(args.term),
                    _single(args.above, "--above"),
                    bundle=args.bundle,
                )
            elif args.command == "verify-bundle":
                result = verify_bundle(args.bundle)
            else:
                result = verify_text(read_certificate(args.certificate))
            text = json.dumps(result, indent=2) + "\n"
            if getattr(args, "out", None):
                with fresh_output(args.out) as stream:
                    stream.write(text.encode("utf-8"))
            else:
                sys.stdout.write(text)
            if args.command == "assess":
                return {"above": 0, "not_above": 1, "not_certified": 3, "undecidable": 4}[
                    result["status"]
                ]
            verdict = result["result"] if args.command == "verify-bundle" else result
            if verdict["status"] != "certified":
                return 3
    except (VerificationError, OSError, UnicodeError) as error:
        print("Verification refused: " + str(error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
