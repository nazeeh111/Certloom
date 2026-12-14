"""Exact recipient queries over real dense, sparse and archived proofs."""

import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from fractions import Fraction
from hashlib import sha256
from itertools import product
from pathlib import Path
from unittest.mock import patch

from certloom.artifact import _checked_bundle, verify_bundle, write_bundle
from certloom.assessment import assess
from certloom.cli import main
from certloom.engine import VerificationError, verify
from certloom.producer import make_certificate, make_sparse_certificate

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/presentation/transient-proof.zip"


def exact(record):
    return Fraction(int(record["numerator"]), int(record["denominator"]))


class RecipientTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "system.json"
        self.write(make_certificate([[1]], [1], [0], [[1]]))

    def write(self, document):
        self.source.write_text(json.dumps(document))

    def call(self, code, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            result = main(["assess", *map(str, args)])
        self.assertEqual(result, code, err.getvalue())
        if code == 2:
            self.assertIn("refused", err.getvalue())
            self.assertEqual(out.getvalue(), "")
        else:
            self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue()) if out.getvalue() else None

    def test_archived_contrast_and_plain_input_are_the_same_question(self):
        before = ARCHIVE.read_bytes()
        with zipfile.ZipFile(ARCHIVE) as archive:
            self.source.write_bytes(archive.read("certificate.json"))
        expected = assess(self.source, {19: "1", 399: "-1"}, "0.8")
        report = self.call(0, ARCHIVE, "--term", 19, "--term", "399:-1", "--above", "0.8")
        self.assertEqual(report["status"], "above")
        self.assertEqual(report["certificate_sha256"], sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(report["display"]["lower"], "0.800706409276042206")
        self.assertEqual(report["display"]["upper"], "0.800706409276053179")
        self.assertEqual(report, {**expected, "bundle_checksums": "verified"})
        self.assertLess(len(json.dumps(report, indent=2)), 2048)
        self.assertEqual(ARCHIVE.read_bytes(), before)

    def test_decimal_query_does_not_round_to_the_producers_binary64_threshold(self):
        doc = make_certificate([[1]], [0.1], [0.1], [[1]], {"index": 0, "above": 0.1})
        self.write(doc)
        self.assertEqual(verify(doc)["decision"]["status"], "not_above")
        result = assess(self.source, {0: "1"}, "0.1")
        self.assertEqual(result["status"], "above")
        self.assertEqual(exact(result["lower"]), Fraction.from_float(0.1))
        # The decimal display is deliberately too coarse to settle this query.
        close = assess(self.source, {0: "1e-40"}, "1e-41")
        self.assertEqual(close["display"]["lower"], "0.000000000000000000")
        self.assertEqual(close["status"], "above")

    def test_all_box_corners_and_negative_rounding(self):
        doc = make_sparse_certificate(
            [0, 1, 2, 3], [0, 1, 2], [3, 5, 7], [2, 1, 8], [-1, 2, 1], [1, 3, 2]
        )
        self.write(doc)
        # For this diagonal example derive each bound directly from the inputs.
        tau = max(Fraction(5, 3), Fraction(9, 15), Fraction(1, 14))
        corners = product(*[(x - w * tau, x + w * tau) for x, w in zip([-1, 2, 1], [1, 3, 2])])
        values = [a / 10 - 2 * b + 3 * c for a, b, c in corners]
        result = assess(self.source, {0: ".1", 1: "-2", 2: "3"}, "0")
        self.assertEqual(exact(result["lower"]), min(values))
        self.assertEqual(exact(result["upper"]), max(values))
        self.assertLessEqual(Fraction(result["display"]["lower"]), min(values))
        self.assertGreaterEqual(Fraction(result["display"]["upper"]), max(values))

    def test_strict_boundary_exits_and_no_claim_without_a_proof(self):
        for text, code, status in [
            ("-2", 0, "above"),
            ("1", 1, "not_above"),
            ("-1", 4, "undecidable"),
        ]:
            result = self.call(code, self.source, "--term", 0, "--above", text)
            self.assertEqual(result["proof_status"], "certified")
            self.assertEqual(result["status"], status)
        failed = ROOT / "examples/fipy-uniform-refusal.json"
        result = self.call(3, failed, "--term", 0, "--above", "0")
        self.assertEqual(result["status"], "not_certified")
        self.assertNotIn("lower", result)

    def test_invalid_request_and_no_clobber(self):
        dest = self.root / "answer.json"
        for term in ("-1", "1", "0:", "0:NaN", "0:0", "0:1/3", "00:1e1000", "0:" + "1" * 129):
            self.call(2, self.source, "--term", term, "--above", "0", "--out", dest)
        self.call(2, self.source, "--term", 0, "--term", "00:-1", "--above", "1")
        self.assertFalse(dest.exists())
        self.call(4, self.source, "--term", 0, "--above", "0", "--out", dest)
        before = dest.read_bytes()
        self.call(2, self.source, "--term", 0, "--above", "2", "--out", dest)
        self.assertEqual(dest.read_bytes(), before)
        for terms, threshold in [({False: "1"}, "0"), ({0: 0.5}, "0"), ({0: "1"}, 0.1)]:
            with self.assertRaises(VerificationError):
                assess(self.source, terms, threshold)

    def test_checked_archive_required_even_when_stored_answer_looks_valid(self):
        bundle = self.root / "handoff"
        write_bundle(self.source.read_text(), bundle)
        self.call(4, bundle, "--bundle", "--term", 0, "--above", "0")
        with zipfile.ZipFile(bundle) as original:
            files = {name: original.read(name) for name in original.namelist()}
        files["certificate.json"] += b" "
        with zipfile.ZipFile(bundle, "w") as updated:
            for name, data in files.items():
                updated.writestr(name, data)
        self.call(2, bundle, "--bundle", "--term", 0, "--above", "0")

    def test_large_receipt_is_readable_or_never_published(self):
        n = 4096
        dest = self.root / "proof.zip"

        def diagonal(x):
            return json.dumps(
                make_sparse_certificate(
                    list(range(n + 1)), list(range(n)), [3] * n, [1] * n, [x] * n, [1] * n
                )
            )

        with self.assertRaisesRegex(VerificationError, "2 MiB"):
            write_bundle(diagonal(2**-1074), dest)
        self.assertFalse(dest.exists())
        write_bundle(diagonal(2**-300), dest)
        result = verify_bundle(dest)["result"]
        self.assertEqual(result["status"], "certified")
        self.assertEqual(len(result["enclosures"]), n)

    def test_live_query_edit_cannot_change_reported_terms(self):
        terms = {19: "1", 399: "-1"}

        def read_while_editing(path):
            terms[19] = "-1"
            return _checked_bundle(path)

        with patch("certloom.assessment._checked_bundle", read_while_editing):
            report = assess(ARCHIVE, terms, "0.8")
        self.assertEqual(report["status"], "above")
        recorded = {t["index"]: t["coefficient"] for t in report["terms"]}
        self.assertEqual(recorded, {19: "1", 399: "-1"})
        self.assertEqual(assess(ARCHIVE, recorded, report["above"]), report)

    def test_repeated_or_empty_options_are_refused_before_output(self):
        request = [ARCHIVE, "--term", "19", "--term", "399:-1"]
        dest = self.root / "answer.json"
        for first in ("1", "malformed", "0.8"):
            self.call(2, *request, "--above", first, "--above", "0.8", "--out", dest)
            self.assertFalse(dest.exists())
        self.call(2, *request, "--above", "0.8", "--out", "")
        self.call(
            2, *request, "--above", "0.8", "--out", dest, "--out", self.root / "different.json"
        )
        self.assertFalse(dest.exists())
        self.assertEqual(self.call(0, *request, "--above", "0.8")["status"], "above")
        self.assertEqual(self.call(1, *request, "--above", "1")["status"], "not_above")
