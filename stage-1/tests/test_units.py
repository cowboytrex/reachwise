"""Unit tests for the pure helpers in app/validate.py, app/state.py and app/planner.py."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import state as st  # noqa: E402
from app import validate as v  # noqa: E402
from app.planner import _exploit_factor  # noqa: E402


class ValidateUnits(unittest.TestCase):
    def test_parse_version_accepts_triplets(self):
        self.assertEqual(v.parse_version("1.2.3"), (1, 2, 3))
        self.assertEqual(v.parse_version("0.0.0"), (0, 0, 0))

    def test_parse_version_rejects_bad_text(self):
        for bad in ("1.2", "01.2.3", "1.2.3.4", "a.b.c", "", None, 3):
            self.assertIsNone(v.parse_version(bad), bad)

    def test_is_int_excludes_bool(self):
        self.assertTrue(v.is_int(5))
        self.assertFalse(v.is_int(True))
        self.assertFalse(v.is_int(5.0))

    def test_need_object_rejects_unknown_and_missing(self):
        with self.assertRaises(v.ApiError) as ctx:
            v.need_object({"a": 1, "zz": 2}, ("a",))
        self.assertEqual(ctx.exception.status, 422)
        with self.assertRaises(v.ApiError):
            v.need_object({}, ("a",))
        with self.assertRaises(v.ApiError):
            v.need_object([1], ("a",))

    def test_day_of_requires_non_negative_int(self):
        self.assertEqual(v.day_of({"day": 0}), 0)
        for bad in ({"day": -1}, {"day": "3"}, {"day": True}, {}):
            with self.assertRaises(v.ApiError):
                v.day_of(bad)


class StateUnits(unittest.TestCase):
    def test_fix_days_bands(self):
        self.assertEqual(st.fix_days(100), 7)
        self.assertEqual(st.fix_days(90), 7)
        self.assertEqual(st.fix_days(89), 30)
        self.assertEqual(st.fix_days(70), 30)
        self.assertEqual(st.fix_days(69), 90)
        self.assertEqual(st.fix_days(40), 90)
        self.assertEqual(st.fix_days(39), 180)
        self.assertEqual(st.fix_days(0), 180)

    def test_dep_json_is_package_ordered_and_copies_windows(self):
        dep = st.Dep("d1", "t1", 3, [0, 3])
        dep.packages["libz"] = "1.0.0"
        j = dep.json()
        self.assertEqual(j["packages"], [{"package": "libz", "version": "1.0.0"}])
        self.assertIsNone(j["last_scan_day"])
        j["windows"].append(9)
        self.assertEqual(dep.windows, [0, 3])

    def test_canonical_is_key_order_independent(self):
        self.assertEqual(st.canonical({"b": 1, "a": 2}), st.canonical({"a": 2, "b": 1}))


class PlannerUnits(unittest.TestCase):
    def _adv(self, **kw):
        base = {"severity": 75, "likelihood": 0, "published_day": 0, "exploited_day": None}
        base.update(kw)
        return base

    def test_exploit_factor_is_ten_once_exploited(self):
        self.assertEqual(_exploit_factor(self._adv(exploited_day=3), 5), 10.0)

    def test_exploit_factor_is_one_with_zero_likelihood(self):
        self.assertAlmostEqual(_exploit_factor(self._adv(likelihood=0), 10), 1.0)

    def test_exploit_factor_stays_within_bounds(self):
        for lk in (0, 1, 500, 1000):
            for day in (0, 1, 50):
                f = _exploit_factor(self._adv(likelihood=lk), day)
                self.assertGreaterEqual(f, 1.0)
                self.assertLessEqual(f, 10.0)


if __name__ == "__main__":
    unittest.main()
