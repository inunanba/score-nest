"""Offline comparison of fixed synthetic score exports; no scoring execution."""
import argparse
import hashlib
import html
import json
import math
from pathlib import Path


def compare(payload):
    if not isinstance(payload, dict) or set(payload) != {"baseline_version", "candidate_version", "scale", "cases"}:
        raise ValueError("Expected baseline_version, candidate_version, scale, cases")
    for key in ("baseline_version", "candidate_version", "scale"):
        if not isinstance(payload[key], str) or not payload[key].strip():
            raise ValueError("Missing version or scale")
    cases = payload["cases"]
    if not isinstance(cases, list) or not 1 <= len(cases) <= 100:
        raise ValueError("Use 1 to 100 fixed synthetic cases")
    seen = set()
    results = []
    groups = {}
    for case in cases:
        if not isinstance(case, dict) or set(case) != {"case_id", "quality_group", "baseline", "candidate", "expected_equal"}:
            raise ValueError("Invalid case fields")
        cid, group = case["case_id"], case["quality_group"]
        if not isinstance(cid, str) or not cid or cid in seen or not isinstance(group, str) or not group:
            raise ValueError("Case IDs must be unique; quality group is required")
        seen.add(cid)
        if type(case["expected_equal"]) is not bool:
            raise ValueError("expected_equal must be a boolean")
        for score in (case["baseline"], case["candidate"]):
            if score is not None and (type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 100):
                raise ValueError("Scores must be finite 0..100 numbers or null")
        known = case["baseline"] is not None and case["candidate"] is not None
        row = dict(case, status="CHECKED" if known else "UNKNOWN",
                   delta=round(case["candidate"] - case["baseline"], 6) if known else None,
                   reason="Required score missing" if not known else "Comparable score pair")
        if payload["scale"] != "points_0_100":
            row.update(status="UNKNOWN", delta=None, reason="Scale is not the supported shared 0..100 scale")
        results.append(row)
        groups.setdefault(group, []).append(row)
    violations = []
    for group, rows in sorted(groups.items()):
        declared = {r["expected_equal"] for r in rows}
        if len(declared) != 1:
            raise ValueError("Conflicting expectation within quality group")
        if rows[0]["expected_equal"]:
            if len(rows) < 2 or any(r["status"] == "UNKNOWN" for r in rows):
                for r in rows:
                    r.update(status="UNKNOWN", delta=None, reason="Equal-quality comparison needs all pair scores")
            else:
                base_spread = max(r["baseline"] for r in rows) - min(r["baseline"] for r in rows)
                new_spread = max(r["candidate"] for r in rows) - min(r["candidate"] for r in rows)
                if new_spread != 0 or base_spread != 0:
                    violations.append(dict(quality_group=group, baseline_spread=base_spread,
                                           candidate_spread=new_spread,
                                           case_ids=sorted(r["case_id"] for r in rows)))
                    for r in rows:
                        r.update(status="FAIL", reason=f"Equal-quality group: baseline spread {base_spread}; candidate spread {new_spread}")
    results.sort(key=lambda r: r["case_id"])
    unknown = sum(r["status"] == "UNKNOWN" for r in results)
    return dict(baseline_version=payload["baseline_version"], candidate_version=payload["candidate_version"],
                scale=payload["scale"], changed_cases=sum(r["delta"] not in (0, None) for r in results),
                equality_violations=len(violations), unknown_cases=unknown,
                verdict="REVIEW" if violations else "INCOMPLETE" if unknown else "PASS_FIXED_CASES",
                cases=results, violations=violations)


def render(report):
    esc = lambda value: html.escape(str(value), quote=True)
    rows = "".join(f'<tr><td>{esc(r["case_id"])}</td><td>{esc(r["quality_group"])}</td>'
                   f'<td>{esc(r["baseline"])}</td><td>{esc(r["candidate"])}</td>'
                   f'<td>{esc(r["delta"])}</td><td>{esc(r["status"])}</td><td>{esc(r["reason"])}</td></tr>'
                   for r in report["cases"])
    return '''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self'">
<title>Score Nest — review score changes</title><style>
body{font:16px system-ui;background:#f6f4ef;color:#183c3a;max-width:1100px;margin:40px auto;padding:20px}
h1{font-size:40px;margin-bottom:0}header{display:flex;align-items:center;gap:20px}img{width:84px}
.cards{display:flex;gap:20px;flex-wrap:wrap;margin:28px 0}.cards p{background:white;padding:20px;border:1px solid #b0c5bc;border-radius:14px;min-width:160px}
strong{display:block;font-size:28px}table{border-collapse:collapse;background:white;width:100%}th,td{text-align:left;padding:12px;border-bottom:1px solid #d6e0da}caption{text-align:left;margin:15px 0;font-weight:bold}.scroll{overflow:auto}footer{margin-top:24px;color:#45635e}
</style><header><img src="logo.svg" alt="A bird with two eyes and a check card"><div><h1>Score Nest</h1><p>See why scores change before you ship a rule.</p></div></header>''' + (
        f'<p>{esc(report["baseline_version"])} → {esc(report["candidate_version"])} · {esc(report["verdict"])}</p>'
        f'<section class="cards"><p>Changed cases<strong>{report["changed_cases"]}</strong></p>'
        f'<p>Equal-quality groups to review<strong>{report["equality_violations"]}</strong></p>'
        f'<p>Missing evidence<strong>{report["unknown_cases"]}</strong></p></section>'
        '<div class="scroll"><table><caption>Fixed-case evidence</caption><thead><tr>'
        '<th>Case</th><th>Quality group</th><th>Before</th><th>After</th><th>Delta</th><th>Status</th><th>Reason</th>'
        f'</tr></thead><tbody>{rows}</tbody></table></div><footer>Credit: inunanba · Local fixed synthetic data</footer></html>')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--html", type=Path)
    args = parser.parse_args()
    try:
        data = args.fixture.read_bytes()
        if len(data) > 100000:
            raise ValueError("Fixture too large")
        report = compare(json.loads(data))
        report["input_raw_sha256"] = hashlib.sha256(data).hexdigest()
        if args.html:
            args.html.write_text(render(report), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
        return 0 if report["verdict"] == "PASS_FIXED_CASES" else 2
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"verdict": "UNKNOWN", "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
