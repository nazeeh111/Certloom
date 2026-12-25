#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Certify NumPy solutions of a 1D Poisson system and verify the exported proof bundle.

Discretizing -u'' = 1 on the unit interval produces a tridiagonal linear system.
Solving it with numpy.linalg.solve in float64 or float32 returns a numerical
vector without an error bound against the exact solution of the stored equations.

This script certifies both solves with Certloom (using numpy.linalg.inv as the
approximate inverse), prints each certified error radius, exports the float64
certificate as a proof bundle, replays verify-bundle as a recipient would, and
evaluates two midpoint threshold queries against the verified bundle.

Bounds cover the stored binary64 linear system only, not finite-difference
discretization error. Requires NumPy.

Run from the repository root:

    python3 examples/numpy_poisson_certificate.py
"""

import json
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from certloom.engine import verify  # noqa: E402
from certloom.producer import make_certificate  # noqa: E402

INTERVALS = 33
MIDPOINT = INTERVALS // 2 - 1


def certloom(*args):
    proc = subprocess.run(
        [sys.executable, "-m", "certloom", *map(str, args)],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    return proc.returncode, proc.stdout, proc.stderr


def as_float(record):
    return float(Fraction(int(record["numerator"]), int(record["denominator"])))


def poisson_system(intervals):
    h = 1.0 / intervals
    n = intervals - 1
    A = (np.diag(np.full(n, 2.0))
         + np.diag(np.full(n - 1, -1.0), 1)
         + np.diag(np.full(n - 1, -1.0), -1)) / h**2
    b = np.ones(n)
    return A, b


def main():
    A, b = poisson_system(INTERVALS)
    n = len(b)
    R = np.linalg.inv(A)
    x64 = np.linalg.solve(A, b)
    x32 = np.linalg.solve(A.astype(np.float32), b.astype(np.float32)).astype(np.float64)

    print(f"Poisson system: {n} unknowns, {INTERVALS} intervals, right-hand side 1")
    certificates = {}
    for label, x in (("float64", x64), ("float32", x32)):
        doc = make_certificate(A.tolist(), b.tolist(), x.tolist(), R.tolist())
        result = verify(doc)
        certificates[label] = doc
        print(f"numpy {label} solve: {result['status']}, midpoint {x[MIDPOINT]:.12f}, "
              f"certified radius {as_float(result['radius']):.3e}, "
              f"largest change from float64 {np.max(np.abs(x - x64)):.3e}")
        if result["status"] != "certified":
            return 1

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        cert_path = work / "poisson-float64.json"
        cert_path.write_text(json.dumps(certificates["float64"]))
        bundle = work / "poisson-proof.zip"
        code, out, err = certloom("bundle", cert_path, "--out", bundle)
        if code != 0:
            sys.stderr.write(err)
            return 1
        info = json.loads(out)
        print(f"bundle written: {info['members']} members")

        code, out, err = certloom("verify-bundle", bundle)
        if code != 0:
            sys.stderr.write(err)
            return 1
        checked = json.loads(out)
        print(f"recipient check: checksums {checked['checksums']}, checker {checked['checker']}, "
              f"result {checked['result']['status']}")

        for threshold in ("0.1248", "0.1249"):
            code, out, err = certloom("assess", bundle, "--term", str(MIDPOINT), "--above", threshold)
            answer = json.loads(out)
            print(f"midpoint above {threshold}: {answer['status']} "
                  f"(enclosure {answer['display']['lower']} to {answer['display']['upper']}, exit {code})")

    print("continuous solution peaks at 0.125; the bounds above cover the discrete system only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
