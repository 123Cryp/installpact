"""v0.2.20: a declared default never causes an early unproven ruling for a
later installment.

Before this change a declared default accelerated every later installment at
once, so a later proof that did not qualify could be ruled NOT_PROVEN inside
its own cure window while the default was still only provisional. If the
default was then contested and reversed, that later installment stayed final
and unpaid, and a genuine on-time payment could no longer be proven. Since
0.2.22 every installment is judged only on its own schedule.
"""
import json
import unittest

from _bootstrap import (
    PAYEE, PAYER, STRANGER, GRACE, WINDOW, FIRST_DUE, make_contract, active, as_, set_now, now_offset, explorer,
    tx_json, url_for, due, ag_of, inst_of, finalize_all, balanced,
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


def verify(c, ag, index, page):
    with explorer({page[0]: page[1]}):
        return as_(STRANGER, c, "verify_installment", ag, index)


class NoEarlyUnprovenRulingAfterADefault(unittest.TestCase):
    def test_reversed_default_leaves_the_later_installment_provable(self):
        c, ag = provisional_default()
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        with self.assertRaises(Exception):
            verify(c, ag, 1, (url_for(3), "nothing"))
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(2)])
        verify(c, ag, 0, (url_for(2), tx_json(2, FIRST_DUE - 10)))
        self.assertTrue(ag_of(c, ag)["breach"]["contested"])
        finalize_all(c, ag)
        self.assertIsNone(ag_of(c, ag)["breach"])
        self.assertEqual(ag_of(c, ag)["reversed_defaults"], [0])
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(4)])
        out = json.loads(verify(c, ag, 1, (url_for(4), tx_json(4, FIRST_DUE + 50))))
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")
        self.assertEqual(inst_of(c, ag, 1)["status"], "ruled")

    def test_contested_default_also_blocks_the_early_unproven_ruling(self):
        c, ag = provisional_default()
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(2)])
        verify(c, ag, 0, (url_for(2), tx_json(2, FIRST_DUE - 10)))
        self.assertTrue(ag_of(c, ag)["breach"]["contested"])
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        with self.assertRaises(Exception) as caught:
            verify(c, ag, 1, (url_for(3), "nothing"))
        self.assertIn("payment window is still open", str(caught.exception))

    def test_the_wait_leaves_accounting_balanced(self):
        c, ag = provisional_default()
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        with self.assertRaises(Exception):
            verify(c, ag, 1, (url_for(3), "nothing"))
        self.assertTrue(balanced(c)["balanced"])

    def test_settlement_after_a_reversed_default_counts_the_later_installment_as_paid(self):
        c, ag = provisional_default()
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        with self.assertRaises(Exception):
            verify(c, ag, 1, (url_for(3), "nothing"))
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(2)])
        verify(c, ag, 0, (url_for(2), tx_json(2, FIRST_DUE - 10)))
        finalize_all(c, ag)
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(4)])
        verify(c, ag, 1, (url_for(4), tx_json(4, FIRST_DUE + 50)))
        set_now(due(1) + 100)
        as_(PAYER, c, "submit_proof", ag, 2, [url_for(5)])
        verify(c, ag, 2, (url_for(5), tx_json(5, due(1) + 50)))
        finalize_all(c, ag)
        set_now(due(2) + GRACE + WINDOW + 1)
        out = json.loads(as_(STRANGER, c, "settle_agreement", ag))
        self.assertEqual(out["settlement"]["unproven"], 0)
        self.assertEqual(out["settlement"]["paid_on_time"], 3)
        self.assertEqual(out["settlement"]["outcome"], "FULFILLED")
        self.assertTrue(balanced(c)["balanced"])

    def test_unverified_proof_expires_once_the_default_is_final(self):
        c, ag = provisional_default()
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        set_now(now_offset() + WINDOW + 1)
        as_(STRANGER, c, "finalize_installment", ag, 0)
        set_now(due(1) + GRACE + 3 * WINDOW + 10)
        as_(STRANGER, c, "expire_unverified", ag, 1)
        self.assertEqual(inst_of(c, ag, 1)["final_ruling"], "NOT_PROVEN")


if __name__ == "__main__":
    unittest.main()
