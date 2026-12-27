"""v0.2.21: a provisional default never shortens a later proof deadline.

Before this change a declared, uncontested default shortened the proof window
of every later installment to one window after the declaration. If the
default was then contested and reversed, the original deadline of the later
installment could already have passed, the payer had no chance to file the
blocked proof, and settlement credited its stake share to the payee. Since
0.2.22 no default shortens any deadline (test_v0222_default_independence.py).
"""
import json
import unittest

from _bootstrap import (
    PAYEE, PAYER, STRANGER, GRACE, WINDOW, FIRST_DUE, make_contract, active, as_, set_now, explorer, tx_json,
    url_for, due, ag_of, inst_of, finalize_all, balanced, view_of,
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


if __name__ == "__main__":
    unittest.main()
