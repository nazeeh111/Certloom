# Ask a new question of a certificate

A recipient may need a difference across two cells, a weighted mean or a
stricter threshold than the producer checked. Certloom recomputes all component
enclosures with the installed engine. It derives only the requested quantity
and leaves the input unchanged.

```python
from certloom.assessment import assess

answer = assess(
    "docs/presentation/transient-proof.zip",
    {19: "1", 399: "-1"},
    above="0.8",
)
print(answer["proof_status"], answer["status"])  # certified above
print(answer["display"]["lower"])              # 0.800706409276042206
```

## What follows from the bounds

For each requested component, write the verified interval as `[lᵢ, uᵢ]`
and the coefficient as `cᵢ`. Multiplication by a negative coefficient
exchanges the two endpoints. For `y = Σ cᵢ xᵢ` this gives

```text
L = Σ min(cᵢ lᵢ, cᵢ uᵢ)
U = Σ max(cᵢ lᵢ, cᵢ uᵢ)
L ≤ y ≤ U
```

For the [FiPy proof](presentation/transient-proof.zip), the lower bound on
`x[19] − x[399]` subtracts the **upper** bound of component 399 from the
**lower** bound of 19. The range is exact over the product of the intervals.
It can overestimate what is possible under the full equations because the
components may be related. See [interval arithmetic basics](https://interval.louisiana.edu/GLOBSOL/whatisop/node6.html).

The input system contains exact binary64 values. Each caller-supplied
coefficient and threshold is a decimal string interpreted directly as a
[Python fraction](https://docs.python.org/3/library/fractions.html). In
particular, the exact decimal `"0.1"` is slightly smaller than the binary64
value normally called `0.1`. A strict comparison can distinguish them.
Only the final display rounds, away from the enclosed values.

## Reproducing a decision

- Use a certificate JSON path or a matching trusted proof ZIP. The `.zip`
  suffix selects bundle verification. Pass `--bundle` or `bundle=True` for
  an archive with another suffix. The archived checker is never executed.
- Specify each zero-based index once. Omit terms with zero coefficient.
  Decimal text accepts a sign, decimal point and optional exponent with up
  to three digits. Each number is at most 128 characters. For a negative
  exponent-form threshold, use `--above=-1e-8`. The index count cannot
  exceed the number of components.
- The `certloom-assessment-v1` report records the question, the original
  certificate SHA-256, archive checksum status when applicable and the
  [decision status](../README.md#check-a-contrast). The exact normalized
  bounds are `lower` and `upper`. The `display` strings are outward-rounded
  to 18 decimal places. Failed proof premises yield a reason without bounds.
- Supply one threshold and at most one nonempty output path. The Python
  API snapshots the coefficients before reading the proof, so later edits
  to a form cannot change the terms reported for that decision.
- Save the report with `--out answer.json` at a fresh path. Keep the
  certificate or proof alongside it. A recipient can rerun the same question
  and compare both the digest and the result. A matching digest establishes
  byte identity only. This assessment makes no claim about authorship,
  measurements or approximation of a physical system.
