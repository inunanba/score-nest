"""Offline comparison of fixed synthetic score exports; no scoring execution."""
import argparse
import hashlib
import html
import json
import math
from pathlib import Path


BASE_FIELDS = {"case_id", "quality_group", "baseline", "candidate", "expected_equal"}


def check_score(score):
    if score is not None and (type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 100):
        raise ValueError("Scores must be finite 0..100 numbers or null")


def check_breakdown(breakdown):
    """Optional per-criterion sub-scores: {"criterion": {"baseline": n, "candidate": n}}."""
    if not isinstance(breakdown, dict) or not 1 <= len(breakdown) <= 20:
        raise ValueError("breakdown must map 1 to 20 criteria to baseline/candidate scores")
    for name, pair in breakdown.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Criterion names must be non-empty strings")
        if not isinstance(pair, dict) or set(pair) != {"baseline", "candidate"}:
            raise ValueError("Each criterion needs exactly baseline and candidate")
        check_score(pair["baseline"])
        check_score(pair["candidate"])


SUM_TOLERANCE = 1e-9  # allowed float rounding when checking that breakdown parts add up to the total


def num(x):
    return f"{x:.10g}"


def suggest(group, rows):
    """Show which declared breakdown items moved, only when the breakdown is checked as additive.

    Never edits scoring code and never asserts a real-world cause; a person decides.
    """
    rows = sorted(rows, key=lambda r: r["case_id"])
    problems = []
    missing = [r["case_id"] for r in rows if "breakdown" not in r]
    if missing:
        problems.append(f"no breakdown for {', '.join(missing)}")
    with_bd = [r for r in rows if "breakdown" in r]
    keysets = {r["case_id"]: set(r["breakdown"]) for r in with_bd}
    all_keys = sorted(set().union(*keysets.values())) if keysets else []
    for cid, keys in keysets.items():
        if keys != set(all_keys):
            problems.append(f"{cid} lacks item(s) {', '.join(sorted(set(all_keys) - keys))}")
    for r in with_bd:
        for name, pair in sorted(r["breakdown"].items()):
            for side in ("baseline", "candidate"):
                if pair[side] is None:
                    problems.append(f"{r['case_id']} has no {side} score for '{name}'")
        for side in ("baseline", "candidate"):
            parts = [p[side] for p in r["breakdown"].values()]
            if r[side] is None or any(p is None for p in parts):
                continue
            total = math.fsum(parts)
            if abs(total - r[side]) > SUM_TOLERANCE:
                problems.append(f"{r['case_id']} {side}: items add up to {num(total)}, total score is {num(r[side])}")
    changes = {}
    for r in with_bd:
        for name, pair in r["breakdown"].items():
            if pair["baseline"] is not None and pair["candidate"] is not None:
                changes.setdefault(name, {})[r["case_id"]] = pair["candidate"] - pair["baseline"]
    component_changes = {n: dict(sorted(m.items())) for n, m in sorted(changes.items())}
    head = f"Cases you marked as equal quality in '{group}'"
    if problems:
        return dict(quality_group=group, attribution="ATTRIBUTION_UNVERIFIED", problems=problems,
                    component_changes=component_changes, items=[], rule_variants=[],
                    summary=f"{head} still need review. The breakdown could not be checked against the total scores, "
                            "so Score Nest lists the item changes as declared and names no cause.")
    items = []
    for name, moves in component_changes.items():
        spread = max(moves.values()) - min(moves.values())
        if spread != 0:
            low = min(moves.values())
            behind = [c for c, m in moves.items() if m == low]
            others = [c for c, m in moves.items() if m != low]
            items.append(dict(item=name, spread=spread, moves=moves, cases_behind=behind,
                              text=f"'{name}' changed {', '.join(behind)} by {num(low)} points; "
                                   + "; ".join(f"{c} by {num(moves[c])}" for c in others) + "."))
    items.sort(key=lambda i: (-i["spread"], i["item"]))
    variants = []
    for i in items:
        variants.append(f"Variant 1: test a rule that undoes the '{i['item']}' change, then rerun Score Nest on every fixed case.")
        variants.append(f"Variant 2: check how '{i['item']}' is scored for each fixed case against the intended rule, then rerun Score Nest on every fixed case.")
    if items:
        summary = (f"{head}: the breakdown adds up to each total score, and it shows the change in " + ", ".join(f"'{i['item']}' (spread {num(i['spread'])} points)" for i in items)
                   + " alongside the score gap. A person chooses what to test.")
    else:
        summary = (f"{head} still need review. No between-case difference in declared item changes stands out. "
                   f"Each total is checked within the breakdown check tolerance ({SUM_TOLERANCE:g} points); "
                   "compare the exact baseline and candidate scores.")
    return dict(quality_group=group, attribution="CHECKED_ADDITIVE", problems=[], component_changes=component_changes,
                items=items, rule_variants=variants, summary=summary)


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
        if not isinstance(case, dict) or not BASE_FIELDS <= set(case) <= BASE_FIELDS | {"breakdown"}:
            raise ValueError("Invalid case fields")
        if "breakdown" in case:
            check_breakdown(case["breakdown"])
        cid, group = case["case_id"], case["quality_group"]
        if not isinstance(cid, str) or not cid or cid in seen or not isinstance(group, str) or not group:
            raise ValueError("Case IDs must be unique; quality group is required")
        seen.add(cid)
        if type(case["expected_equal"]) is not bool:
            raise ValueError("expected_equal must be a boolean")
        for score in (case["baseline"], case["candidate"]):
            check_score(score)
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
    with_breakdown = any("breakdown" in c for c in cases)
    unknown = sum(r["status"] == "UNKNOWN" for r in results)
    return dict(baseline_version=payload["baseline_version"], candidate_version=payload["candidate_version"],
                scale=payload["scale"], changed_cases=sum(r["delta"] not in (0, None) for r in results),
                equality_violations=len(violations), unknown_cases=unknown,
                verdict="REVIEW" if violations else "INCOMPLETE" if unknown else "PASS_FIXED_CASES",
                cases=results, violations=violations,
                **({"suggestions": [suggest(v["quality_group"], groups[v["quality_group"]]) for v in violations]}
                   if with_breakdown else {}))


def fix_html(report, esc):
    items = report.get("suggestions") or []
    if not items:
        return ""
    parts = ['<style>.fix{background:#fff7e3;border:1px solid #edac52;border-radius:14px;padding:4px 20px;margin-top:24px}'
             '.fix h2{font-size:22px}.sum{font-size:18px}</style><section class="fix"><h2>Which item changed, and rule variants to test</h2>']
    for s in items:
        parts.append(f'<p><strong class="sum">{esc(s["summary"])}</strong></p><ul>')
        parts += [f'<li>{esc(c["text"])}</li>' for c in s["items"]]
        parts += [f'<li>Breakdown check: {esc(p)}</li>' for p in s["problems"]]
        parts.append('</ul><ol>' + "".join(f'<li>{esc(f)}</li>' for f in s["rule_variants"]) + '</ol>')
    parts.append('<p>Score Nest only suggests. It never edits scoring code; a person decides.</p></section>')
    return "".join(parts)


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
        f'</tr></thead><tbody>{rows}</tbody></table></div>{fix_html(report, esc)}<footer>Credit: inunanba · Local fixed synthetic data</footer></html>')


def explain(report):
    lines = [f"Verdict: {report['verdict']}",
             f"Changed cases: {report['changed_cases']} | Equal-quality groups to review: {report['equality_violations']} | Missing evidence: {report['unknown_cases']}"]
    for v in report["violations"]:
        lines.append(f"Group '{v['quality_group']}': gap {v['baseline_spread']:g} points before, {v['candidate_spread']:g} points after ({', '.join(v['case_ids'])}).")
    for s in report.get("suggestions", []):
        lines.append(s["summary"])
        lines += [f"  - {c['text']}" for c in s["items"]]
        lines += [f"  - Breakdown check: {p}" for p in s["problems"]]
        if s["problems"] and s["component_changes"]:
            lines.append("  Item changes as declared: " + "; ".join(
                f"'{n}' " + ", ".join(f"{c} {num(m)}" for c, m in moves.items()) for n, moves in s["component_changes"].items()))
        if s["rule_variants"]:
            lines.append("Rule variants to test:")
            lines += [f"  {f}" for f in s["rule_variants"]]
    if report.get("suggestions"):
        lines.append("Score Nest only suggests. It never edits scoring code; a person decides.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--html", type=Path)
    parser.add_argument("--explain", action="store_true", help="print a plain-English summary instead of JSON")
    args = parser.parse_args()
    try:
        data = args.fixture.read_bytes()
        if len(data) > 100000:
            raise ValueError("Fixture too large")
        report = compare(json.loads(data))
        report["input_raw_sha256"] = hashlib.sha256(data).hexdigest()
        if args.html:
            args.html.write_text(render(report), encoding="utf-8")
        print(explain(report) if args.explain else json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
        return 0 if report["verdict"] == "PASS_FIXED_CASES" else 2
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"verdict": "UNKNOWN", "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
