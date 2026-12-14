"""Recipient-chosen linear questions about a freshly verified enclosure."""

import re
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from .artifact import _checked_bundle, read_certificate
from .engine import MAX_SPARSE_DIMENSION, VerificationError, decimal_bound, verify_text

_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?")


def _decimal(text):
    if not isinstance(text, str) or len(text) > 128 or not _DECIMAL.fullmatch(text):
        raise VerificationError(
            "Use decimal text up to 128 characters with at most three exponent digits."
        )
    # The caller's decimal is exact. Passing through float would change the question.
    return Fraction(text)


def _endpoint(record):
    return Fraction(int(record["numerator"]), int(record["denominator"]))


def _record(value):
    return {
        "numerator": str(value.numerator),
        "denominator": str(value.denominator),
    }


def assess(path, terms, above, *, bundle=False):
    """Check sum(coefficient * solution[index]) > above for a JSON or ZIP proof.

    Supply a dict mapping distinct zero-based indices to exact decimal strings.
    A .zip suffix selects the trusted bundle reader. Use bundle=True for a
    bundle with a different filename. The caller never supplies the proof result.
    """
    threshold = _decimal(above)
    if not isinstance(terms, dict):
        raise VerificationError("Supply a dictionary of component coefficients.")
    # Never consult the caller's live form again while verification is running.
    terms = dict(terms)
    if not 1 <= len(terms) <= MAX_SPARSE_DIMENSION:
        raise VerificationError("Supply one nonzero coefficient per requested component.")
    weights = {}
    for index, text in terms.items():
        if type(index) is not int or not 0 <= index < MAX_SPARSE_DIMENSION:
            raise VerificationError("Component indices must be nonnegative integers below 4096.")
        weights[index] = _decimal(text)
        if not weights[index]:
            raise VerificationError("Omit terms with zero coefficients.")

    if bundle or Path(path).suffix.lower() == ".zip":
        checked, identity = _checked_bundle(path)
        result = checked["result"]
        checksums = checked["checksums"]
    else:
        text = read_certificate(path)
        result = verify_text(text)
        identity = sha256(text.encode("utf-8")).hexdigest()
        checksums = None

    if max(weights) >= result["dimension"]:
        raise VerificationError(f"Requested index outside dimension {result['dimension']}.")
    report = {
        "schema": "certloom-assessment-v1",
        "certificate_sha256": identity,
        "bundle_checksums": checksums,
        "dimension": result["dimension"],
        "proof_status": result["status"],
        "terms": [{"index": i, "coefficient": terms[i]} for i in sorted(terms)],
        "above": above,
        "scope": "Exact decimal query over component enclosures of the stored binary64 system.",
    }
    if result["status"] != "certified":
        return {**report, "status": "not_certified", "reason": result["reason"]}

    lower = upper = Fraction(0)
    for index, weight in weights.items():
        interval = result["enclosures"][index]
        left = weight * _endpoint(interval["lower"])
        right = weight * _endpoint(interval["upper"])
        lower += min(left, right)
        upper += max(left, right)
    status = "above" if lower > threshold else "not_above" if upper <= threshold else "undecidable"
    return {
        **report,
        "status": status,
        "lower": _record(lower),
        "upper": _record(upper),
        "display": {
            "lower": decimal_bound(lower, places=18, direction="lower"),
            "upper": decimal_bound(upper, places=18, direction="upper"),
        },
    }
