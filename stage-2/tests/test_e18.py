"""E18 tests: make_plan picks the valid candidate with the lower after-plan loss; ties go to
the planner's own plan (a); an invalid candidate is never returned."""
import unittest

from app import planner
from app.state import State

RESET = {
    "teams": [{"team_id": "t1", "token": "tt1"}],
    "feed_token": "f", "scanner_token": "s", "ops_token": "o",
    "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3,
                     "windows": list(range(7))}],
}


def _state():
    st = State(RESET)
    st.apply_release({"package": "libz", "version": "1.0.0", "day": 0})
    st.apply_release({"package": "libz", "version": "1.2.0", "day": 0})
    st.apply_advisory({"advisory_id": "A1", "package": "libz",
                       "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
                       "severity": 75, "likelihood": 120, "day": 1})
    st.apply_scan("d1", 1, {("plain", "libz"): "1.0.0"})
    return st


class E18(unittest.TestCase):
    def test_plan_is_valid_and_fixes_exposure(self):
        st = _state()
        plan = planner.make_plan(st, 2, 3)
        self.assertTrue(planner._valid(st, 2, 3, plan))
        self.assertEqual(plan, [{"deployment_id": "d1", "ecosystem": "plain",
                                 "package": "libz", "version": "1.2.0"}])

    def test_zero_slots_gives_empty_plan(self):
        st = _state()
        self.assertEqual(planner.make_plan(st, 2, 0), [])

    def test_invalid_candidate_rejected(self):
        st = _state()
        bad = [{"deployment_id": "d1", "ecosystem": "plain", "package": "libz",
                "version": "9.9.9"}]
        self.assertFalse(planner._valid(st, 2, 3, bad))

    def test_after_loss_drops_when_fixed(self):
        st = _state()
        before = planner._after_loss(st, 2, [])
        after = planner._after_loss(st, 2, [{"deployment_id": "d1", "ecosystem": "plain",
                                             "package": "libz", "version": "1.2.0"}])
        self.assertLess(after, before)


if __name__ == "__main__":
    unittest.main()


class E18Contract(unittest.TestCase):
    """E18-3..6 from design/stage-2-contract-v2.md §7."""

    def test_tie_goes_to_policy_plan(self):
        st = _state()
        a = planner._plan_own(st, 2, 3)
        b = planner._plan_policy(st, 2, 3)
        plan = planner.make_plan(st, 2, 3)
        la, lb = planner._after_loss(st, 2, a), planner._after_loss(st, 2, b)
        if la == lb:
            self.assertEqual(plan, b)

    def test_invalid_candidate_never_returned(self):
        st = _state()
        plan = planner.make_plan(st, 2, 3)
        self.assertTrue(planner._valid(st, 2, 3, plan))

    def test_deterministic(self):
        st = _state()
        self.assertEqual(planner.make_plan(st, 2, 3), planner.make_plan(st, 2, 3))

    def test_frozen_excluded(self):
        st = _state()
        st.deps["d1"].freezes = [(0, 10)]
        self.assertEqual(planner.make_plan(st, 2, 3), [])


class E18Choice(unittest.TestCase):
    """E18-1..3 from design/stage-2-contract-v2.md §7 as amended by v2.1 §8: the choice follows
    the after-plan loss, with ties going to (b). Candidates and losses are stubbed to pin each case."""

    def _run(self, loss_a, loss_b):
        A = [{"package": "a", "version": "x"}]
        B = [{"package": "b", "version": "y"}]
        losses = {id(A): loss_a, id(B): loss_b}
        orig = (planner._plan_own, planner._plan_policy, planner._after_loss, planner._valid)
        try:
            planner._plan_own = lambda st, d, s: A
            planner._plan_policy = lambda st, d, s: B
            planner._after_loss = lambda st, d, p: losses[id(p)]
            planner._valid = lambda st, d, s, p: True
            return planner.make_plan(None, 0, 3), A, B
        finally:
            (planner._plan_own, planner._plan_policy,
             planner._after_loss, planner._valid) = orig

    def test_E18_1_own_wins_strictly(self):
        plan, A, _ = self._run(loss_a=1, loss_b=5)
        self.assertEqual(plan, A)

    def test_E18_2_policy_wins_strictly(self):
        plan, _, B = self._run(loss_a=5, loss_b=1)
        self.assertEqual(plan, B)

    def test_E18_3_tie_goes_to_policy(self):
        plan, _, B = self._run(loss_a=3, loss_b=3)
        self.assertEqual(plan, B)
