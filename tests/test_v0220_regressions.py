"""v0.2.20: an early unproven ruling for a later installment waits until the
declared default is final.

Before this change a declared default accelerated every later installment at
once, so a later proof that did not qualify could be ruled NOT_PROVEN inside
its own cure window while the default was still only provisional. If the
default was then contested and reversed, that later installment stayed final
and unpaid, and a genuine on-time payment could no longer be proven.
"""
import json
import unittest

from _bootstrap import (
    PAYEE, PAYER, STRANGER, GRACE, WINDOW, FIRST_DUE, make_contract, active, as_, set_now, now_offset,
    explorer, tx_json, url_for, due, ag_of, inst_of, finalize_all, balanced, iso, appeal_installment, draw, vote_all,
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


class EarlyUnprovenRulingWaitsForDefault(unittest.TestCase):
    def test_nonqualifying_later_proof_is_refused_while_the_default_is_provisional(self):
        c, ag = provisional_default()
        self.assertTrue(c._default_pending(ag_of(c, ag), 1))
        self.assertFalse(c._accelerated(ag_of(c, ag), 1))
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        with self.assertRaises(Exception) as caught:
            verify(c, ag, 1, (url_for(3), "nothing"))
        self.assertIn("not final", str(caught.exception))
        inst = c._load_inst(ag, 1)
        self.assertEqual(inst["status"], "submitted")
        self.assertIsNone(inst["tier1_ruling"])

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
        self.assertFalse(c._accelerated(ag_of(c, ag), 1))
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

    def test_final_default_allows_the_early_unproven_ruling(self):
        c, ag = provisional_default()
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        with self.assertRaises(Exception):
            verify(c, ag, 1, (url_for(3), "nothing"))
        set_now(now_offset() + WINDOW + 1)
        as_(STRANGER, c, "finalize_installment", ag, 0)
        self.assertEqual(inst_of(c, ag, 0)["final_ruling"], "NOT_PROVEN")
        self.assertTrue(c._default_final(ag_of(c, ag)))
        out = json.loads(verify(c, ag, 1, (url_for(3), "nothing")))
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")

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

    def test_unproven_ruling_after_the_cure_window_also_waits(self):
        c, ag = provisional_default()
        keep_declared_open(c, ag)
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        set_now(due(1) + GRACE + 50)
        with self.assertRaises(Exception) as caught:
            verify(c, ag, 1, (url_for(3), "nothing"))
        self.assertIn("not final", str(caught.exception))
        self.assertEqual(inst_of(c, ag, 1)["status"], "submitted")

    def test_unverified_proof_cannot_expire_under_a_provisional_default(self):
        c, ag = provisional_default()
        keep_declared_open(c, ag)
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        set_now(due(1) + GRACE + 3 * WINDOW + 10)
        with self.assertRaises(Exception) as caught:
            as_(STRANGER, c, "expire_unverified", ag, 1)
        self.assertIn("not final", str(caught.exception))
        self.assertEqual(inst_of(c, ag, 1)["status"], "submitted")

    def test_unverified_proof_expires_once_the_default_is_final(self):
        c, ag = provisional_default()
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        set_now(now_offset() + WINDOW + 1)
        as_(STRANGER, c, "finalize_installment", ag, 0)
        set_now(due(1) + GRACE + 3 * WINDOW + 10)
        as_(STRANGER, c, "expire_unverified", ag, 1)
        self.assertEqual(inst_of(c, ag, 1)["final_ruling"], "NOT_PROVEN")

    def test_finalizing_a_stored_unproven_ruling_waits_for_the_default(self):
        c, ag = provisional_default()
        inst = c._load_inst(ag, 1)
        inst["status"] = "ruled"
        inst["tier1_ruling"] = "NOT_PROVEN"
        inst["appeal_deadline"] = iso(now_offset() + 10)
        c._save_inst(inst)
        set_now(now_offset() + 20)
        with self.assertRaises(Exception) as caught:
            as_(STRANGER, c, "finalize_installment", ag, 1)
        self.assertIn("not final", str(caught.exception))
        self.assertEqual(inst_of(c, ag, 1)["status"], "ruled")

    def test_settlement_does_not_finalize_a_dependent_unproven_ruling(self):
        c, ag = provisional_default()
        inst = c._load_inst(ag, 1)
        inst["status"] = "ruled"
        inst["tier1_ruling"] = "NOT_PROVEN"
        inst["appeal_deadline"] = iso(now_offset() + 10)
        c._save_inst(inst)
        set_now(now_offset() + 100)
        with self.assertRaises(Exception):
            as_(STRANGER, c, "settle_agreement", ag)
        self.assertEqual(inst_of(c, ag, 1)["status"], "ruled")
        self.assertEqual(ag_of(c, ag)["status"], "active")

    def test_a_jury_cannot_make_an_unproven_outcome_final_under_a_provisional_default(self):
        c = make_contract()
        ag = active(c, jurors=5)
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(1)])
        set_now(due(0) + GRACE + 5)
        with explorer({url_for(1): "explorer is lagging"}):
            as_(STRANGER, c, "verify_installment", ag, 0)
        as_(PAYEE, c, "declare_default", ag, 0)
        keep_declared_open(c, ag)
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        out = json.loads(verify(c, ag, 1, (url_for(3), tx_json(3, FIRST_DUE + 2))))
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")
        appeal_installment(c, ag, 1, by=PAYEE)
        draw(c, ag, 1)
        vote_all(c, ag, 1, {"*": "NOT_PROVEN"})
        self.assertFalse(c._default_final(ag_of(c, ag)))
        with explorer({url_for(3): "nothing"}):
            try:
                as_(STRANGER, c, "finalize_jury", ag, 1)
            except Exception as error:
                self.assertIn("not final", str(error))
        self.assertNotEqual(inst_of(c, ag, 1).get("final_ruling"), "NOT_PROVEN")

    def test_every_finalization_path_shares_one_guard(self):
        c, ag = provisional_default()
        as_(PAYER, c, "submit_proof", ag, 1, [url_for(3)])
        inst = c._load_inst(ag, 1)
        with self.assertRaises(Exception) as caught:
            c._finalize_inst(inst, "NOT_PROVEN")
        self.assertIn("not final", str(caught.exception))
        self.assertNotEqual(c._load_inst(ag, 1)["status"], "final")
        c._finalize_inst(c._load_inst(ag, 0), "NOT_PROVEN")
        self.assertTrue(c._default_final(ag_of(c, ag)))
        c._finalize_inst(c._load_inst(ag, 1), "NOT_PROVEN")
        self.assertEqual(c._load_inst(ag, 1)["status"], "final")


class DefaultFinalHelper(unittest.TestCase):
    def test_no_default_is_not_final(self):
        c = make_contract()
        ag = active(c)
        self.assertFalse(c._default_final(ag_of(c, ag)))

    def test_ruled_declared_installment_is_not_final(self):
        c, ag = provisional_default()
        self.assertFalse(c._default_final(ag_of(c, ag)))

    def test_unproven_installment_past_its_proof_deadline_is_final(self):
        c = make_contract()
        ag = active(c)
        set_now(due(0) + GRACE + WINDOW + 1)
        as_(PAYEE, c, "declare_default", ag, 0)
        self.assertTrue(c._default_final(ag_of(c, ag)))

    def test_final_unpaid_declared_installment_is_final(self):
        c, ag = provisional_default()
        set_now(now_offset() + WINDOW + 1)
        as_(STRANGER, c, "finalize_installment", ag, 0)
        self.assertTrue(c._default_final(ag_of(c, ag)))

    def test_contested_default_is_not_final(self):
        c, ag = provisional_default()
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(2)])
        verify(c, ag, 0, (url_for(2), tx_json(2, FIRST_DUE - 10)))
        self.assertFalse(c._default_final(ag_of(c, ag)))


if __name__ == "__main__":
    unittest.main()
