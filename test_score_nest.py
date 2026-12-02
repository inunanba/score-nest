import copy
import unittest
from score_nest import compare, explain, render


class ScoreNestTests(unittest.TestCase):
    def setUp(self):
        self.data = {"baseline_version": "v1", "candidate_version": "v2", "scale": "points_0_100", "cases": [
            {"case_id": "a", "quality_group": "same", "baseline": 80, "candidate": 80, "expected_equal": True},
            {"case_id": "b", "quality_group": "same", "baseline": 80, "candidate": 70, "expected_equal": True}]}

    def test_detects_equal_quality_bias(self):
        r = compare(self.data)
        self.assertEqual((r["verdict"], r["changed_cases"], r["equality_violations"]), ("REVIEW", 1, 1))

    def test_fixed_candidate_passes(self):
        self.data["cases"][1]["candidate"] = 80
        self.assertEqual(compare(self.data)["verdict"], "PASS_FIXED_CASES")

    def test_missing_is_unknown_not_pass_or_fail(self):
        self.data["cases"][1]["candidate"] = None
        r = compare(self.data)
        self.assertEqual((r["verdict"], r["unknown_cases"], r["equality_violations"]), ("INCOMPLETE", 2, 0))

    def test_order_and_labels_do_not_change_result(self):
        first = compare(self.data)
        self.data["cases"].reverse()
        self.assertEqual(compare(self.data), first)

    def test_scale_mismatch_is_unknown(self):
        self.data["scale"] = "different"
        self.assertEqual(compare(self.data)["unknown_cases"], 2)

    def test_duplicates_rejected(self):
        self.data["cases"][1]["case_id"] = "a"
        with self.assertRaises(ValueError): compare(self.data)

    def test_invalid_numbers_rejected(self):
        for v in [True, float("nan"), float("inf"), -1, 101, "80"]:
            self.data["cases"][0]["baseline"] = v
            with self.subTest(v=v), self.assertRaises(ValueError): compare(self.data)

    def test_single_equal_case_is_unknown(self):
        self.data["cases"] = self.data["cases"][:1]
        self.assertEqual(compare(self.data)["verdict"], "INCOMPLETE")

    def test_expectation_conflict_rejected(self):
        self.data["cases"][1]["expected_equal"] = False
        with self.assertRaises(ValueError): compare(self.data)

    def test_no_undeclared_payload_fields(self):
        self.data["command"] = "not executed"
        with self.assertRaises(ValueError): compare(self.data)

    def test_html_escapes_untrusted_labels(self):
        self.data["cases"][0]["case_id"] = '<script>alert(1)</script>'
        page = render(compare(self.data))
        self.assertNotIn('<script>', page)
        self.assertIn('&lt;script&gt;', page)

    def test_repeatable_and_input_preserved(self):
        original = copy.deepcopy(self.data)
        self.assertEqual(compare(self.data), compare(self.data))
        self.assertEqual(self.data, original)


class SuggestTests(unittest.TestCase):
    def setUp(self):
        bd = lambda acc, lat_b, lat_c: {"accuracy": {"baseline": acc, "candidate": acc}, "latency": {"baseline": lat_b, "candidate": lat_c}}
        self.data = {"baseline_version": "v1", "candidate_version": "v2", "scale": "points_0_100", "cases": [
            {"case_id": "a", "quality_group": "same", "baseline": 80, "candidate": 80, "expected_equal": True, "breakdown": bd(56, 24, 24)},
            {"case_id": "b", "quality_group": "same", "baseline": 80, "candidate": 70, "expected_equal": True, "breakdown": bd(56, 24, 14)}]}

    def one(self, data=None):
        return compare(data or self.data)["suggestions"][0]

    def test_names_item_and_points_when_breakdown_adds_up(self):
        s = self.one()
        self.assertEqual(s["attribution"], "CHECKED_ADDITIVE")
        self.assertEqual([(i["item"], i["spread"], i["cases_behind"]) for i in s["items"]], [("latency", 10, ["b"])])
        self.assertEqual(len(s["rule_variants"]), 2)
        self.assertIn("undoes the 'latency' change", s["rule_variants"][0])
        self.assertIn("against the intended rule", s["rule_variants"][1])
        self.assertNotIn("same way to every case", " ".join(s["rule_variants"]))

    def test_files_without_breakdown_have_no_suggestions_key(self):
        for c in self.data["cases"]:
            del c["breakdown"]
        self.assertNotIn("suggestions", compare(self.data))

    def test_partial_breakdown_is_unverified(self):
        del self.data["cases"][0]["breakdown"]
        s = self.one()
        self.assertEqual((s["attribution"], s["items"], s["rule_variants"]), ("ATTRIBUTION_UNVERIFIED", [], []))
        self.assertIn("no breakdown for a", s["problems"])

    def test_fixed_rule_has_no_suggestions(self):
        self.data["cases"][1]["candidate"] = 80
        self.data["cases"][1]["breakdown"]["latency"]["candidate"] = 24
        r = compare(self.data)
        self.assertEqual((r["verdict"], r["suggestions"]), ("PASS_FIXED_CASES", []))

    def test_invalid_breakdown_rejected(self):
        bad = [{}, {"": {"baseline": 1, "candidate": 1}}, {"lat": {"baseline": 1}}, {"lat": {"baseline": 1, "candidate": 101}},
               {"lat": {"baseline": 1, "candidate": "9"}}, ["lat"]]
        for b in bad:
            self.data["cases"][0]["breakdown"] = b
            with self.subTest(b=b), self.assertRaises(ValueError): compare(self.data)

    def test_order_does_not_change_suggestions(self):
        first = compare(self.data)
        self.data["cases"].reverse()
        self.assertEqual(compare(self.data), first)

    def test_html_shows_item_section_and_escapes(self):
        for c in self.data["cases"]:
            c["breakdown"]["<b>x</b>"] = c["breakdown"].pop("latency")
        page = render(compare(self.data))
        self.assertIn("rule variants to test", page)
        self.assertNotIn("<b>x</b>", page)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", page)

    def test_explain_is_plain_text(self):
        text = explain(compare(self.data))
        self.assertTrue(text.startswith("Verdict: REVIEW"))
        self.assertIn("'latency' changed b by -10 points; a by 0.", text)
        self.assertIn("never edits scoring code", text)

    # Regression tests for Work review R-20261202-grokbot-work-bittensor-suggest-01-WORK-01
    def test_regression_unreconciled_breakdown_names_no_cause(self):
        """Work probe 1: latency 100 -> 0 while the total moves 80 -> 70 must not be called the cause of the gap."""
        for c, (b, k) in zip(self.data["cases"], [(100, 100), (100, 0)]):
            c["breakdown"] = {"latency": {"baseline": b, "candidate": k}}
        s = self.one()
        self.assertEqual((s["attribution"], s["items"], s["rule_variants"]), ("ATTRIBUTION_UNVERIFIED", [], []))
        self.assertIn("b candidate: items add up to 0, total score is 70", s["problems"])
        self.assertEqual(s["component_changes"], {"latency": {"a": 0, "b": -100}})
        self.assertNotIn("comes from", s["summary"])
        self.assertEqual(compare(self.data)["verdict"], "REVIEW")

    def test_regression_weighted_breakdown_is_unverified(self):
        for c in self.data["cases"]:
            c["breakdown"] = {"accuracy": {"baseline": 80, "candidate": 80}, "latency": {"baseline": 80, "candidate": c["candidate"]}}
        self.assertEqual(self.one()["attribution"], "ATTRIBUTION_UNVERIFIED")

    def test_regression_mismatched_item_keys_are_reported(self):
        """Work probe 2: items present for only one case must be reported, never silently dropped."""
        self.data["cases"][0]["breakdown"] = {"common": {"baseline": 80, "candidate": 80}, "only_a": {"baseline": 0, "candidate": 0}}
        self.data["cases"][1]["breakdown"] = {"common": {"baseline": 80, "candidate": 60}, "only_b": {"baseline": 0, "candidate": 10}}
        s = self.one()
        self.assertEqual(s["attribution"], "ATTRIBUTION_UNVERIFIED")
        self.assertIn("a lacks item(s) only_b", s["problems"])
        self.assertIn("b lacks item(s) only_a", s["problems"])
        self.assertIn("only_b", s["component_changes"])
        self.assertIn("Breakdown check: a lacks item(s) only_b", explain(compare(self.data)))

    def test_regression_null_item_is_reported(self):
        self.data["cases"][1]["breakdown"]["latency"]["candidate"] = None
        s = self.one()
        self.assertEqual(s["attribution"], "ATTRIBUTION_UNVERIFIED")
        self.assertIn("b has no candidate score for 'latency'", s["problems"])

    def test_regression_sub_micro_gap_keeps_explanation(self):
        """Work probe 3: a 1e-8 total gap that triggers REVIEW must keep its item explanation (no rounding away)."""
        for c, k in zip(self.data["cases"], [80, 79.99999999]):
            c["candidate"] = k
            c["breakdown"] = {"sum": {"baseline": 80, "candidate": k}}
        r = compare(self.data)
        s = r["suggestions"][0]
        self.assertEqual((r["verdict"], s["attribution"]), ("REVIEW", "CHECKED_ADDITIVE"))
        self.assertEqual([i["item"] for i in s["items"]], ["sum"])
        self.assertNotEqual(s["items"][0]["spread"], 0)
        self.assertIn("by -9.999993722e-09 points", s["items"][0]["text"])

    def test_regression_gap_inside_tolerance_is_stated(self):
        for c, k in zip(self.data["cases"], [80, 80 - 1e-12]):
            c["candidate"] = k
            c["breakdown"] = {"sum": {"baseline": 80, "candidate": 80}}
        r = compare(self.data)
        s = r["suggestions"][0]
        self.assertEqual((r["verdict"], s["items"]), ("REVIEW", []))
        self.assertIn("within the breakdown check tolerance", s["summary"])
        self.assertNotIn("total gap is within", s["summary"])

    def test_regression_existing_gap_with_no_item_change_is_not_called_tiny(self):
        """Work recheck 02: a 10-point gap that already existed (a 80->80, b 70->70) must not be described as within tolerance."""
        for c, v in zip(self.data["cases"], [80, 70]):
            c["baseline"] = c["candidate"] = v
            c["breakdown"] = {"sum": {"baseline": v, "candidate": v}}
        r = compare(self.data)
        s = r["suggestions"][0]
        self.assertEqual((r["verdict"], s["attribution"], s["items"]), ("REVIEW", "CHECKED_ADDITIVE", []))
        self.assertNotIn("total gap is within", s["summary"])
        self.assertIn("No between-case difference in declared item changes stands out.", s["summary"])
        self.assertIn("compare the exact baseline and candidate scores", s["summary"])
        for c, v in zip(self.data["cases"], [85, 75]):  # same +5 change on every case keeps the 10-point gap
            c["candidate"] = v
            c["breakdown"]["sum"]["candidate"] = v
        self.assertNotIn("total gap is within", compare(self.data)["suggestions"][0]["summary"])

    def test_regression_three_cases_show_each_case_move(self):
        """Offsetting moves across three cases: every case's item change is shown, not only a total."""
        bd = lambda lat_c: {"accuracy": {"baseline": 56, "candidate": 56}, "latency": {"baseline": 24, "candidate": lat_c}}
        self.data["cases"] = [
            {"case_id": "a", "quality_group": "same", "baseline": 80, "candidate": 85, "expected_equal": True, "breakdown": bd(29)},
            {"case_id": "b", "quality_group": "same", "baseline": 80, "candidate": 75, "expected_equal": True, "breakdown": bd(19)},
            {"case_id": "c", "quality_group": "same", "baseline": 80, "candidate": 80, "expected_equal": True, "breakdown": bd(24)}]
        s = self.one()
        self.assertEqual(s["items"][0]["moves"], {"a": 5, "b": -5, "c": 0})
        self.assertEqual(s["items"][0]["spread"], 10)


if __name__ == "__main__": unittest.main()
