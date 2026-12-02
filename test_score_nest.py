import copy
import unittest
from score_nest import compare, render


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


if __name__ == "__main__": unittest.main()
