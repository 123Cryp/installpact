"""v0.2.22: a declared default never touches any other installment.

Three reviews found three variants of one flaw: a default declared on one
installment changed the proof deadline or the ruling of a later one. The rule
is now structural: every installment is judged only on its own schedule, fixed
at creation. Besides the three reported scenarios, a differential test runs
the same random history with and without default declarations and requires the
same result for every call and every installment.
"""
import json
import random
import unittest

from _bootstrap import (
    PAYEE, PAYER, STRANGER, STAKE, GRACE, WINDOW, FIRST_DUE, make_contract, active, as_, set_now, explorer,
    tx_json, url_for, due, ag_of, inst_of, finalize_all, balanced, iso, view_of,
)


def attempt(fn):
    try:
        return True, fn()
    except AssertionError:
        raise
    except Exception as error:
        return False, str(error)


def verify(c, ag, index, n, page):
    with explorer({url_for(n): page}):
        return json.loads(as_(STRANGER, c, "verify_installment", ag, index))["tier1_ruling"]


def settle(c, ag):
    return json.loads(as_(STRANGER, c, "settle_agreement", ag))["settlement"]


class ReportedScenarios(unittest.TestCase):
    def ruled_default(self):
        c = make_contract()
        ag = active(c, installment_count=2)
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(1)])
        set_now(due(0) + GRACE + 5)
        self.assertEqual(verify(c, ag, 0, 1, "nothing"), "NOT_PROVEN")
        as_(PAYEE, c, "declare_default", ag, 0)
        return c, ag

    def test_review_1_no_early_unproven_ruling_for_a_later_installment(self):
        c, ag = self.ruled_default()
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        ok, error = attempt(lambda: verify(c, ag, 1, 3, "nothing"))
        self.assertFalse(ok)
        self.assertIn("payment window is still open", error)
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(2)])
        self.assertEqual(verify(c, ag, 0, 2, tx_json(2, FIRST_DUE - 10)), "PAID_ON_TIME")
        finalize_all(c, ag)
        self.assertEqual(ag_of(c, ag)["reversed_defaults"], [0])
        set_now(due(1) - 5)
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(4)])
        self.assertEqual(verify(c, ag, 1, 4, tx_json(4, due(1) - 60)), "PAID_ON_TIME")
        set_now(due(1) + GRACE + WINDOW + 1)
        self.assertEqual(settle(c, ag)["outcome"], "FULFILLED")

    def test_review_2_a_later_proof_is_accepted_up_to_its_own_deadline(self):
        c, ag = self.ruled_default()
        set_now(due(1) + GRACE + WINDOW)
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(4)])
        self.assertEqual(verify(c, ag, 1, 4, tx_json(4, due(1) - 60)), "PAID_ON_TIME")

    def test_review_3_a_late_declaration_does_not_close_a_later_installment(self):
        # Declared after the proof deadline of #1 plus one window, while the
        # proof window of #2 is open.
        for ruled in (False, True):
            with self.subTest(ruled=ruled):
                if ruled:
                    c = make_contract()
                    ag = active(c, installment_count=2)
                    as_(PAYER, c, "submit_proof", ag, 0, [url_for(1)])
                    set_now(due(0) + GRACE + 5)
                    verify(c, ag, 0, 1, "nothing")
                else:
                    c = make_contract()
                    ag = active(c, installment_count=2)
                declared_at = due(1) + GRACE + 10
                self.assertGreater(declared_at, due(0) + GRACE + 2 * WINDOW)
                set_now(declared_at)
                as_(PAYEE, c, "declare_default", ag, 0)
                v = view_of(c, ag, 1)
                self.assertEqual(v["proof_deadline"], iso(due(1) + GRACE + WINDOW))
                ok, error = attempt(lambda: settle(c, ag))
                self.assertFalse(ok)
                self.assertIn("not final yet", error)
                as_(PAYER, c, "submit_proof", ag, 1, [url_for(4)])
                self.assertEqual(verify(c, ag, 1, 4, tx_json(4, due(1) - 60)), "PAID_ON_TIME")
                set_now(due(1) + GRACE + 3 * WINDOW)
                out = settle(c, ag)
                self.assertEqual((out["paid_on_time"], out["unproven"]), (1, 1))
                self.assertTrue(balanced(c)["balanced"])


class DefaultIsOnlyARecord(unittest.TestCase):
    def test_deadlines_are_the_anchored_schedule_in_every_default_state(self):
        c = make_contract()
        ag = active(c)

        def check():
            for i in range(3):
                v = view_of(c, ag, i)
                self.assertEqual(v["proof_deadline"], iso(due(i) + GRACE + WINDOW))
                self.assertEqual(v["proof_deadline"], v["scheduled_proof_deadline"])
        check()
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(1)])
        set_now(due(0) + GRACE + 5)
        verify(c, ag, 0, 1, "nothing")
        as_(PAYEE, c, "declare_default", ag, 0)
        check()
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(2)])
        verify(c, ag, 0, 2, tx_json(2, FIRST_DUE - 10))
        self.assertTrue(ag_of(c, ag)["breach"]["contested"])
        check()
        c._finalize_inst(inst_of(c, ag, 0), "NOT_PROVEN")
        self.assertIn("restored_at", ag_of(c, ag)["breach"])
        check()

    def test_a_far_installment_can_still_be_paid_after_a_default(self):
        c = make_contract()
        ag = active(c, installment_count=4)
        set_now(due(0) + GRACE + WINDOW + 1)
        as_(PAYEE, c, "declare_default", ag, 0)
        for i in (1, 2, 3):
            set_now(due(i) - 5)
            as_(PAYER, c, "submit_proof", ag, i, [url_for(i + 1)])
            self.assertEqual(verify(c, ag, i, i + 1, tx_json(i + 1, due(i) - 60)), "PAID_ON_TIME")
        set_now(due(3) + GRACE + WINDOW + 1)
        out = settle(c, ag)
        self.assertEqual((out["paid_on_time"], out["unproven"], out["to_payee"]), (3, 1, str(STAKE + STAKE // 4)))


class DifferentialHistory(unittest.TestCase):
    RUNS = 400

    def history(self, rng):
        count = rng.choice((2, 3, 4))
        shape = dict(installment_count=count, interval_seconds=rng.choice((900, 1200, 3600)),
                     grace_seconds=rng.choice((300, 600, 900)), window_seconds=rng.choice((600, 1500, 3000)))
        shape["grace_seconds"] = min(shape["grace_seconds"], shape["interval_seconds"])
        last = FIRST_DUE + shape["interval_seconds"] * (count - 1) + shape["grace_seconds"]
        end = last + 5 * shape["window_seconds"]
        steps = []
        for at in sorted(rng.randrange(FIRST_DUE - 600, end) for _ in range(rng.randrange(10, 40))):
            steps.append((at, rng.choice(("good", "good", "bad", "verify", "verify", "finalize", "expire", "declare",
                                          "declare", "settle")), rng.randrange(count)))
        if rng.random() < 0.5:
            i = rng.randrange(count)
            at = FIRST_DUE + shape["interval_seconds"] * i + shape["grace_seconds"] + 1
            steps += [(at + 20 * n, kind, i) for n, kind in enumerate(("bad", "verify", "declare", "good", "verify"))]
            steps.sort(key=lambda step: step[0])
        steps += [(end + 10 * shape["window_seconds"], kind, i) for i in range(count) for kind in ("verify", "expire")]
        steps += [(end + 20 * shape["window_seconds"], "finalize", i) for i in range(count)]
        steps.append((end + 30 * shape["window_seconds"], "settle", 0))
        return shape, steps

    def play(self, shape, steps, declare):
        c = make_contract()
        ag = active(c, **shape)
        trace, declared, pages = [], 0, {}
        for i in range(shape["installment_count"]):
            pages[url_for(i + 1)] = tx_json(i + 1, FIRST_DUE + shape["interval_seconds"] * i - 30)
        pages[url_for(90)] = "nothing"
        for at, kind, i in steps:
            set_now(at)
            if kind == "declare":
                if declare:
                    declared += attempt(lambda: as_(PAYEE, c, "declare_default", ag, i))[0]
            elif kind in ("good", "bad"):
                n = i + 1 if kind == "good" else 90
                trace.append(attempt(lambda: as_(PAYER, c, "submit_proof", ag, i, [url_for(n)]))[0])
            elif kind == "verify":
                with explorer(pages):
                    trace.append(attempt(lambda: as_(STRANGER, c, "verify_installment", ag, i))[0])
            elif kind == "finalize":
                trace.append(attempt(lambda: as_(STRANGER, c, "finalize_installment", ag, i))[0])
            elif kind == "expire":
                trace.append(attempt(lambda: as_(STRANGER, c, "expire_unverified", ag, i))[0])
            else:
                trace.append(attempt(lambda: settle(c, ag))[0])
            state = []
            for k in range(shape["installment_count"]):
                v = view_of(c, ag, k)
                state.append((v["status"], v["ruling"], v["proof_deadline"], v["appeal_deadline"], v["tx_hash"]))
            trace.append((at, kind, i, state, ag_of(c, ag)["status"]))
            self.assertTrue(balanced(c)["balanced"])
        return trace, declared, ag_of(c, ag)

    def test_same_history_with_and_without_defaults(self):
        declared = reversed_count = 0
        for seed in range(self.RUNS):
            shape, steps = self.history(random.Random(seed))
            with_trace, n, with_ag = self.play(shape, steps, True)
            plain_trace, _, plain_ag = self.play(shape, steps, False)
            declared += n
            with self.subTest(seed=seed):
                self.assertEqual(with_trace, plain_trace)
                self.assertEqual(with_ag["status"], "settled")
                a, b = with_ag["settlement"], plain_ag["settlement"]
                for key in ("outcome", "paid_on_time", "paid_in_cure", "unproven", "void", "share"):
                    self.assertEqual(a[key], b[key])
                slashed = int(with_ag["bond_slashed"])
                reversed_count += slashed > 0
                self.assertEqual(int(a["to_payer"]), int(b["to_payer"]) + slashed)
                self.assertEqual(int(a["to_payee"]), int(b["to_payee"]) - slashed)
        self.assertGreater(declared, self.RUNS // 4)
        self.assertGreater(reversed_count, 0)


if __name__ == "__main__":
    unittest.main()
