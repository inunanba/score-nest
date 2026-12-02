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

    def test_names_criterion_and_points(self):
        s = compare(self.data)["suggestions"][0]
        self.assertEqual([(c["criterion"], c["gap_points"], c["cases_behind"]) for c in s["causes"]], [("latency", 10, ["b"])])
        self.assertEqual(len(s["fix_candidates"]), 2)
        self.assertIn("revert the 'latency' change", s["fix_candidates"][0])
        self.assertIn("same way to every case in 'same'", s["fix_candidates"][1])

    def test_files_without_breakdown_have_no_suggestions_key(self):
        for c in self.data["cases"]:
            del c["breakdown"]
        self.assertNotIn("suggestions", compare(self.data))

    def test_partial_breakdown_asks_for_scores(self):
        del self.data["cases"][0]["breakdown"]
        s = compare(self.data)["suggestions"][0]
        self.assertEqual((s["causes"], s["fix_candidates"]), ([], []))
        self.assertIn("Add per-criterion scores", s["summary"])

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

    def test_html_shows_fix_section_and_escapes(self):
        self.data["cases"][0]["breakdown"]["<b>x</b>"] = {"baseline": 1, "candidate": 1}
        self.data["cases"][1]["breakdown"]["<b>x</b>"] = {"baseline": 1, "candidate": 2}
        page = render(compare(self.data))
        self.assertIn("how to fix it", page)
        self.assertNotIn("<b>x</b>", page)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", page)

    def test_explain_is_plain_text(self):
        text = explain(compare(self.data))
        self.assertTrue(text.startswith("Verdict: REVIEW"))
        self.assertIn("'latency' moved b by -10 points, while a moved 0.", text)
        self.assertIn("never edits scoring code", text)


if __name__ == "__main__": unittest.main()
