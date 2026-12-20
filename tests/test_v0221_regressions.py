"""v0.2.21: a provisional default never shortens a later proof deadline.

Before this change a declared, uncontested default shortened the proof window
of every later installment to one window after the declaration. If the
default was then contested and reversed, the original deadline of the later
installment could already have passed, the payer had no chance to file the
blocked proof, and settlement credited its stake share to the payee. Now a
deadline is shortened only once the declared default is final, and the
shortened window starts when the default became final.
"""
import json
import unittest

from _bootstrap import (
    PAYEE, PAYER, STRANGER, GRACE, WINDOW, FIRST_DUE, make_contract, active, as_, set_now, now_offset,
    explorer, tx_json, url_for, due, ag_of, inst_of, finalize_all, balanced, iso, view_of,
)


def provisional_default():
    c = make_contract()
    ag = active(c)
    as_(PAYER, c, "submit_proof", ag, 0, [url_for(1)])
    set_now(due(0) + GRACE + 5)
    with explorer({url_for(1): "explorer is lagging"}):
        as_(STRANGER, c, "verify_installment", ag, 0)
    as_(PAYEE, c, "declare_default", ag, 0)
    return c, ag


def keep_declared_open(c, ag):
    """Hold the declared installment under a pending appeal, so the default
    can still change and stays provisional however much time passes."""
    inst = c._load_inst(ag, 0)
    inst["status"] = "appeal_filed"
    inst["appeal"] = {"appellant": PAYER}
    c._save_inst(inst)


def verify(c, ag, index, page):
    with explorer({page[0]: page[1]}):
        return as_(STRANGER, c, "verify_installment", ag, index)


DECLARED_AT = FIRST_DUE + GRACE + 5
OLD_WINDOW_END = DECLARED_AT + WINDOW
FINAL_AT = DECLARED_AT + WINDOW
NEW_WINDOW_END = FINAL_AT + WINDOW


class ProvisionalDefaultKeepsTheScheduledDeadline(unittest.TestCase):
    def test_deadline_is_the_scheduled_one_while_the_default_is_provisional(self):
        c, ag = provisional_default()
        v = view_of(c, ag, 1)
        self.assertEqual(v["proof_deadline"], v["scheduled_proof_deadline"])
        keep_declared_open(c, ag)
        set_now(OLD_WINDOW_END + 100)
        v = view_of(c, ag, 1)
        self.assertEqual(v["proof_deadline"], v["scheduled_proof_deadline"])

    def test_payer_can_still_prove_a_later_installment_after_the_old_window(self):
        c, ag = provisional_default()
        set_now(OLD_WINDOW_END + 100)
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(4)])
        out = json.loads(verify(c, ag, 1, (url_for(4), tx_json(4, FIRST_DUE + 50))))
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")
        self.assertEqual(inst_of(c, ag, 1)["status"], "ruled")

    def test_that_proof_survives_a_reversal_and_settlement_counts_it_as_paid(self):
        c, ag = provisional_default()
        set_now(DECLARED_AT + 100)
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(2)])
        verify(c, ag, 0, (url_for(2), tx_json(2, FIRST_DUE - 10)))
        self.assertTrue(ag_of(c, ag)["breach"]["contested"])
        set_now(OLD_WINDOW_END + 700)
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(4)])
        verify(c, ag, 1, (url_for(4), tx_json(4, FIRST_DUE + 50)))
        set_now(due(1) + 100)
        as_(PAYER, c, "submit_proof", ag, 2, [url_for(5)])
        verify(c, ag, 2, (url_for(5), tx_json(5, due(1) + 50)))
        finalize_all(c, ag)
        self.assertIsNone(ag_of(c, ag)["breach"])
        self.assertEqual(ag_of(c, ag)["reversed_defaults"], [0])
        out = json.loads(as_(STRANGER, c, "settle_agreement", ag))["settlement"]
        self.assertEqual(out["unproven"], 0)
        self.assertEqual(out["outcome"], "FULFILLED")
        self.assertTrue(balanced(c)["balanced"])

    def test_a_contested_default_does_not_shorten_either(self):
        c, ag = provisional_default()
        set_now(DECLARED_AT + 100)
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(2)])
        verify(c, ag, 0, (url_for(2), tx_json(2, FIRST_DUE - 10)))
        v = view_of(c, ag, 1)
        self.assertEqual(v["proof_deadline"], v["scheduled_proof_deadline"])


class FinalDefaultShortensFromTheMomentItIsFinal(unittest.TestCase):
    def finalize_default(self, at):
        set_now(at)
        as_(STRANGER, c := self.c, "finalize_installment", self.ag, 0)
        self.assertTrue(c._default_final(ag_of(c, self.ag)))

    def setUp(self):
        self.c, self.ag = provisional_default()

    def test_window_starts_at_finality_not_at_the_declaration(self):
        self.finalize_default(OLD_WINDOW_END + 1)
        v = view_of(self.c, self.ag, 1)
        self.assertEqual(v["proof_deadline"], iso(NEW_WINDOW_END))
        self.assertGreater(v["proof_deadline"], iso(OLD_WINDOW_END))

    def test_finality_time_does_not_depend_on_who_finalizes_when(self):
        self.finalize_default(OLD_WINDOW_END + 100)
        self.assertEqual(view_of(self.c, self.ag, 1)["proof_deadline"], iso(NEW_WINDOW_END))

    def test_proof_is_accepted_inside_the_new_window_and_refused_after_it(self):
        self.finalize_default(OLD_WINDOW_END + 1)
        set_now(NEW_WINDOW_END - 1)
        as_(PAYER, self.c, "submit_proof", self.ag, 1, [url_for(4)])
        set_now(NEW_WINDOW_END + 1)
        with self.assertRaises(Exception) as caught:
            as_(PAYER, self.c, "submit_proof", self.ag, 2, [url_for(5)])
        self.assertIn("deadline", str(caught.exception))

    def test_settlement_after_the_new_window_counts_later_installments_unpaid(self):
        self.finalize_default(OLD_WINDOW_END + 1)
        set_now(NEW_WINDOW_END + 1)
        out = json.loads(as_(STRANGER, self.c, "settle_agreement", self.ag))["settlement"]
        self.assertEqual(out["unproven"], 3)
        self.assertTrue(balanced(self.c)["balanced"])

    def test_a_default_on_a_never_proven_installment_is_final_when_declared(self):
        c = make_contract()
        ag = active(c)
        set_now(due(0) + GRACE + WINDOW + 1)
        as_(PAYEE, c, "declare_default", ag, 0)
        self.assertTrue(c._default_final(ag_of(c, ag)))
        v = view_of(c, ag, 1)
        self.assertEqual(v["proof_deadline"], iso(due(0) + GRACE + 2 * WINDOW))


class UnfinalizedUnprovenRulingDoesNotMoveDeadlinesBackwards(unittest.TestCase):
    def test_deadline_is_shortened_from_the_appeal_deadline_without_a_finalize_call(self):
        c, ag = provisional_default()
        appeal_end = int((c._parse_iso(inst_of(c, ag, 0)["appeal_deadline"]) - c._parse_iso(iso(0))).total_seconds())
        set_now(appeal_end + 1)
        self.assertTrue(c._default_final(ag_of(c, ag)))
        before = view_of(c, ag, 2)["proof_deadline"]
        self.assertEqual(before, iso(appeal_end + WINDOW))
        set_now(appeal_end + WINDOW + 300)
        as_(STRANGER, c, "finalize_installment", ag, 0)
        self.assertEqual(view_of(c, ag, 2)["proof_deadline"], before)

    def test_inside_the_appeal_window_the_default_is_not_final(self):
        c, ag = provisional_default()
        self.assertFalse(c._default_final(ag_of(c, ag)))
        v = view_of(c, ag, 2)
        self.assertEqual(v["proof_deadline"], v["scheduled_proof_deadline"])


if __name__ == "__main__":
    unittest.main()
