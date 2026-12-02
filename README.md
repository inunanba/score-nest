<p align="center"><img src="logo.svg" width="120" alt="Score Nest logo: a small bird holding a check card in its nest"></p>

# Score Nest

**See why scores change before you ship a scoring rule.**

When a Bittensor subnet developer changes a scoring rule, Score Nest shows **before release** whether miners who did equal-quality work would now get unequal scores, and **why**: which cases moved, by how many points, and which equal-quality group they belong to. You run it on fixed test cases, read one verdict, and fix the rule before it ever touches rewards.

- Live demo (reasons view): https://inunanba.github.io/score-nest/
- Demo & pitch video (2:33, English narration and subtitles): https://inunanba.github.io/score-nest/score-nest-demo.mp4
- Track: Developer Tools & Infrastructure (Track 2), 2026 Bittensor Global Hackathon
- Credit: inunanba · License: MIT

## Why this matters

In a subnet, validators score miners' work according to the subnet's incentive mechanism, and those scores influence how rewards are distributed ([Bittensor docs](https://docs.learnbittensor.org/learn/introduction), [hackathon brief](https://www.hackquest.io/hackathons/2026-Bittensor-Global-Hackathon)). Subnet creators define those rules and can update them as the subnet evolves. A small edit to a scoring function can move scores without any error message, so two miners who delivered the same quality can quietly end up apart, as in the ten-point example below. Score Nest turns "is this change fair to equal work?" into a check you can run in code review.

## Quick start

Requires Python 3 (standard library only, nothing to install).

```sh
git clone https://github.com/inunanba/score-nest.git
cd score-nest
python3 -m unittest -v                          # 28 tests
python3 score_nest.py before.json --html report.html   # exit 2, verdict REVIEW
python3 score_nest.py corrected.json            # exit 0, verdict PASS_FIXED_CASES
python3 score_nest.py missing.json              # exit 2, verdict INCOMPLETE
```

Open `report.html` in a browser to see the reasons view.

## What it shows

The example compares rule `quality-v1` (before) with `quality-v2-label-offset` (after) on three fixed cases:

| Case | Quality group | Before | After | Status |
|---|---|---|---|---|
| reference-quality-95 | quality-95 | 95 | 95 | CHECKED |
| same-quality-label-A | quality-80 | 80 | 80 | FAIL |
| same-quality-label-B | quality-80 | 80 | 70 | FAIL |

- **before.json → `REVIEW` (exit 2).** Cases A and B are declared equal quality. The new rule gives B 70 instead of 80. Reason shown: `Equal-quality group: baseline spread 0; candidate spread 10`.
- **corrected.json → `PASS_FIXED_CASES` (exit 0).** After fixing the rule so B scores 80 again, the same cases pass: 0 changed cases, 0 equal-quality groups to review.
- **missing.json → `INCOMPLETE` (exit 2).** One score is missing (`null`). Score Nest marks the affected cases `UNKNOWN` and never counts them as a pass or a fail.

The HTML reasons view for each run is published on GitHub Pages:
[REVIEW](https://inunanba.github.io/score-nest/) ·
[PASS_FIXED_CASES](https://inunanba.github.io/score-nest/corrected.html) ·
[INCOMPLETE](https://inunanba.github.io/score-nest/missing.html)

## Suggestions: which item changed (preview, branch `suggest-01`)

If your score files also carry per-item sub-scores (`breakdown`), Score Nest first checks that the items add up to each total score, before and after, with the same items in every case. When they do, it shows **which item changed alongside the gap**, by how many points in each case, and two rule variants to test. When they don't (missing or extra items, empty values, or items that don't add up, for example weighted scores), it keeps the `REVIEW` verdict, marks the explanation `ATTRIBUTION_UNVERIFIED`, lists what didn't match, and names no cause. Score changes are compared exactly, the same way as the verdict, so even a tiny gap keeps its explanation. Files without sub-scores work exactly as before.

```json
"breakdown": {"accuracy": {"baseline": 56, "candidate": 56}, "latency": {"baseline": 24, "candidate": 14}}
```

```sh
python3 score_nest.py before-breakdown.json --explain
```

```text
Verdict: REVIEW
Changed cases: 1 | Equal-quality groups to review: 1 | Missing evidence: 0
Group 'quality-80': gap 0 points before, 10 points after (same-quality-label-A, same-quality-label-B).
Cases you marked as equal quality in 'quality-80': the breakdown adds up to each total score, and it shows the change in 'latency' (spread 10 points) alongside the score gap. A person chooses what to test.
  - 'latency' changed same-quality-label-B by -10 points; same-quality-label-A by 0.
Rule variants to test:
  Variant 1: test a rule that undoes the 'latency' change, then rerun Score Nest on every fixed case.
  Variant 2: check how 'latency' is scored for each fixed case against the intended rule, then rerun Score Nest on every fixed case.
Score Nest only suggests. It never edits scoring code; a person decides.
```

The same explanation appears in the JSON output (`suggestions`) and in the HTML report (`suggest-demo.html`). A person always chooses which variant to test and reruns every fixed case.

## How it works

1. **Input: a small JSON score export.** Version labels for the old and new rule, a shared scale (`points_0_100`), and per case: `case_id`, `quality_group`, `baseline` score, `candidate` score, and `expected_equal`. Export it from your existing scoring tests.
2. **Compare.** For every group declared `expected_equal`, Score Nest computes the score spread under the old rule and under the new rule. Any spread means equal work is scored unequally, and the group is flagged with its case IDs.
3. **Verdict and exit code.** `REVIEW` (unequal scores found), `INCOMPLETE` (missing or non-comparable evidence), or `PASS_FIXED_CASES`. Exit code 0 only on pass, so it drops straight into CI or a pre-merge check.
4. **Evidence.** JSON output (sorted keys, repeatable) with a SHA-256 of the raw input file, plus an optional static HTML report with a reason for every row.

Built-in safeguards:
- Strict input schema: unknown fields, duplicate case IDs, conflicting expectations inside a group, and scores outside finite 0–100 are rejected.
- A different scale makes cases `UNKNOWN` instead of comparing apples to oranges.
- Score Nest reads score files only; it never runs scoring code or external commands.
- No keys, wallets, or network access involved.
- The HTML report escapes every label, contains no scripts, and ships a strict Content-Security-Policy.

## Tests

```sh
python3 -m unittest -v
```

28 tests pass. The original 12 cover the REVIEW / PASS / INCOMPLETE paths, scale mismatch, duplicate IDs, invalid numbers (NaN, infinity, out of range, booleans, strings), case order and labels not changing the result, conflicting expectations, undeclared fields, HTML escaping, and repeatable output that leaves the input untouched. 16 more cover the suggestions: naming the item and points only when the breakdown adds up, backward compatibility, partial or invalid sub-scores, order independence, HTML escaping, the plain-English `--explain` output, and regression checks for breakdowns that don't add up, weighted breakdowns, mismatched or empty items, a sub-micro gap, a gap inside the sum tolerance, an existing gap with no item change, and three cases with offsetting moves.

## Files

| File | Purpose |
|---|---|
| `score_nest.py` | CLI and comparison logic |
| `test_score_nest.py` | 28 unit tests |
| `before-breakdown.json`, `before-breakdown-result.json`, `suggest-demo.html` | Suggestion example with per-item sub-scores |
| `before.json`, `corrected.json`, `missing.json`, `demo.json` | Example score exports |
| `*-result.json` | Reference outputs for the examples |
| `demo.html`, `docs/` | Generated reasons view (GitHub Pages) |
| `docs/score-nest-demo.mp4`, `docs/score-nest-demo.en.srt` | Demo & pitch video and English subtitles |

## 日本語

Score Nest は、Bittensor サブネットの開発者が採点ルールを変えるとき、リリース前に「同じ品質の仕事に違う点数がつかないか」と、その理由（どのケースが何点動いたか）を確認できるツールです。固定のテストケースで変更前と変更後を比べ、`REVIEW`・`PASS_FIXED_CASES`・`INCOMPLETE` の判定と理由つきの表を出します。Python 標準ライブラリだけで動き、28 個のテストが通ります。

Credit: inunanba
