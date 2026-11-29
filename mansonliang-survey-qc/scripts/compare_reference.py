#!/usr/bin/env python3
"""Compare explicit project reference decisions; never infer unlisted labels.

Input: {reference_status: user_confirmed|researcher_provided,
reference_source: str, cases: [{case_id, reference_decision, prior_decision}]}
Decisions: retain/exclude/review/not_assessable. Missing priors are kept separate.
This is descriptive agreement, not an independent performance validation.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

ALLOWED = {"retain", "exclude", "review", "not_assessable"}


def compare(data):
    if data.get("reference_status") not in {"user_confirmed", "researcher_provided"}:
        raise ValueError("Explicit reference status is required")
    if not data.get("reference_source"):
        raise ValueError("Reference provenance is required")
    cases = data.get("cases", [])
    if not cases:
        raise ValueError("No cases")
    seen, matrix, differences = set(), Counter(), []
    for case in cases:
        key = str(case.get("case_id", ""))
        if not key or key in seen:
            raise ValueError("Empty or duplicate case_id: " + key)
        seen.add(key)
        ref, prior = case.get("reference_decision"), case.get("prior_decision")
        if ref not in ALLOWED:
            raise ValueError("Explicit reference decision required: " + key)
        if prior is None:
            prior = "missing_prediction"
        elif prior not in ALLOWED:
            raise ValueError("Unknown prior decision: " + key)
        matrix[(ref, prior)] += 1
        if ref != prior:
            differences.append({"case_id": key, "reference": ref, "prior": prior})
    n_ex = sum(v for (r, _), v in matrix.items() if r == "exclude")
    n_re = sum(v for (r, _), v in matrix.items() if r == "retain")
    n_binary = sum(v for (r, p), v in matrix.items()
                   if r in {"retain", "exclude"} and p in {"retain", "exclude"})
    def fraction(n, d):
        return {"numerator": n, "denominator": d, "value": n / d if d else None}
    return {
        "kind": "project_reference_comparison",
        "independent_validation": False,
        "reference_status": data["reference_status"],
        "reference_source": data["reference_source"],
        "case_count": len(cases),
        "matrix": [{"reference": r, "prior": p, "count": v}
                   for (r, p), v in sorted(matrix.items())],
        "relative_false_retention": fraction(matrix[("exclude", "retain")], n_ex),
        "relative_false_exclusion": fraction(matrix[("retain", "exclude")], n_re),
        "direct_exclusion_recall": fraction(matrix[("exclude", "exclude")], n_ex),
        "direct_exclusion_precision": fraction(matrix[("exclude", "exclude")],
            matrix[("exclude", "exclude")] + matrix[("retain", "exclude")]),
        "reference_exclusions_pending": fraction(matrix[("exclude", "review")] +
            matrix[("exclude", "not_assessable")] + matrix[("exclude", "missing_prediction")], n_ex),
        "binary_decision_coverage": fraction(n_binary, n_re + n_ex),
        "conditional_reference_agreement": fraction(
            matrix[("retain", "retain")] + matrix[("exclude", "exclude")], n_binary),
        "differences": differences,
        "limits": "Descriptive comparison only. Confirmed labels are not independent blind adjudication; updated agreement after copying reference labels is not predictive performance."
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    raw = args.input.read_bytes()
    result = compare(json.loads(raw))
    result["input_sha256"] = hashlib.sha256(raw).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
