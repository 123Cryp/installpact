"""v0.2.23: an evidence page that cannot be fetched never proves non-payment.

Before this change a failed fetch counted as an empty page. verify_installment
is permissionless, so a call made during an explorer outage after the grace
period ruled NOT_PROVEN. After the proof deadline the payer could not file the
proof again, and an appeal judges the evidence frozen at Tier 1, which was
empty.
"""
import json
import unittest

from _bootstrap import (
    M, gl, PAYEE, PAYER, STRANGER, GRACE, WINDOW, make_contract, active, as_, set_now, explorer, tx_json, url_for,
    due, inst_of, balanced,
)

LATE = due(0) + GRACE + WINDOW


class UnavailableEvidence(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c, installment_count=2)
        set_now(LATE - 5)
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url_for(1)])
        set_now(LATE + 5)

    def verify(self, pages, by=PAYEE):
        with explorer(pages):
            return json.loads(as_(by, self.c, "verify_installment", self.ag, 0))["tier1_ruling"]

    def assert_refused(self, pages):
        with self.assertRaises(Exception) as caught:
            self.verify(pages)
        self.assertIn("could not be fetched", str(caught.exception))
        inst = inst_of(self.c, self.ag, 0)
        self.assertEqual((inst["status"], inst["tier1_ruling"], inst["attempts"]), ("submitted", None, 1))

    def test_an_outage_after_the_proof_deadline_does_not_cost_the_payer(self):
        self.assert_refused({})
        self.assertEqual(self.verify({url_for(1): tx_json(1, due(0) - 60)}), "PAID_ON_TIME")

    def test_every_non_200_answer_is_unavailable(self):
        for status in (404, 429, 500, 503):
            with self.subTest(status=status):
                self.assert_refused({url_for(1): gl.nondet.web.Response(status, {}, b"{}")})

    def test_a_readable_page_without_the_payment_is_still_unproven(self):
        self.assertEqual(self.verify({url_for(1): "nothing"}), "NOT_PROVEN")

    def test_a_permanently_unreadable_proof_still_expires(self):
        self.assert_refused({})
        set_now(LATE + 3 * WINDOW)
        as_(STRANGER, self.c, "expire_unverified", self.ag, 0)
        self.assertEqual(inst_of(self.c, self.ag, 0)["final_ruling"], "NOT_PROVEN")
        self.assertTrue(balanced(self.c)["balanced"])

    def test_validators_must_agree_that_a_page_was_unavailable(self):
        cfg = self.c._cfg(json.loads(self.c.get_agreement(self.ag)), 0)
        cfg["now"] = M.InstallPact._now_utc().isoformat()
        with explorer({}):
            down = M._tier1_run([url_for(1)], cfg)
        with explorer({url_for(1): ""}):
            empty = M._tier1_run([url_for(1)], cfg)
        self.assertTrue(down["evidence_unavailable"])
        self.assertFalse(empty["evidence_unavailable"])
        self.assertTrue(M._tier1_agree(down, down))
        self.assertFalse(M._tier1_agree(down, empty))
        self.assertNotIn("fetched", down["frozen"][0])

    def test_one_readable_proof_is_enough(self):
        c = make_contract()
        ag = active(c, installment_count=2)
        cfg = c._cfg(json.loads(c.get_agreement(ag)), 0)
        set_now(LATE)
        cfg["now"] = M.InstallPact._now_utc().isoformat()
        with explorer({url_for(1): tx_json(1, due(0) - 60)}):
            out = M._tier1_run([url_for(1), url_for(2)], cfg)
        self.assertTrue(out["evidence_unavailable"])
        self.assertEqual(out["ruling_pre"], "PAID_ON_TIME")


class AmountMessage(unittest.TestCase):
    def test_malformed_amounts_get_a_matching_message(self):
        for text in ("250.5  USDC", "007 USDC"):
            with self.subTest(text=text), self.assertRaises(Exception) as caught:
                active(make_contract(), amount_per_installment=text)
            self.assertIn("well-formed", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
