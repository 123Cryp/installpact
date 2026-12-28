import json
import unittest
from unittest.mock import patch

from _bootstrap import (
    M, gl, PAYEE, PAYER, STRANGER, RECV, PAYER_EVM, OTHER_EVM, TOKEN, OTHER_TOKEN, STAKE, FIRST_DUE, INTERVAL,
    GRACE, WINDOW, BASE, make_contract, create, active, ag_of, inst_of, view_of, as_, set_now, iso, due, explorer,
    tx_json, tx_hash, url_for, prove, balanced, now_offset,
)
from _bootstrap import PAYER_EVM, make_contract as _mc

CURE_END_0 = FIRST_DUE + GRACE
PROOF_DEADLINE_0 = CURE_END_0 + WINDOW


def submit(c, ag, i, urls, now=None, who=PAYER):
    if now is not None:
        set_now(now)
    return as_(who, c, "submit_proof", ag, i, urls)


def verify(c, ag, i, pages, now=None, llm=None):
    if now is not None:
        set_now(now)
    with explorer(pages, llm=llm):
        return json.loads(as_(STRANGER, c, "verify_installment", ag, i))


class TestSubmitProof(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)

    def test_payer_submits_one_url(self):
        out = json.loads(submit(self.c, self.ag, 0, [url_for(1)], 100))
        self.assertEqual(out["status"], "submitted")
        self.assertEqual(out["urls"], [url_for(1)])
        self.assertEqual(out["attempts"], 1)

    def test_only_the_payer_may_submit(self):
        for who in (PAYEE, STRANGER):
            with self.assertRaises(Exception):
                submit(self.c, self.ag, 0, [url_for(1)], 100, who=who)

    def test_agreement_must_be_active(self):
        ag = create(self.c)
        with self.assertRaises(Exception):
            submit(self.c, ag, 0, [url_for(1)], 100)

    def test_index_must_be_in_range(self):
        for i in (-1, 3, 99):
            with self.assertRaises(Exception):
                submit(self.c, self.ag, i, [url_for(1)], 100)

    def test_urls_are_required(self):
        for urls in ([], [""], ["   "]):
            with self.assertRaises(Exception):
                submit(self.c, self.ag, 0, urls, 100)

    def test_at_most_two_urls(self):
        urls = [url_for(1), "https://api.basescan.org/x", "https://api.basescan.org/y"]
        with self.assertRaises(Exception):
            submit(self.c, self.ag, 0, urls, 100)

    def test_rejected_url_shapes(self):
        bad = [
            "http://base-sepolia.blockscout.com/api/v2/transactions/0x1",
            "https://evil.example/api/v2/transactions/0x1",
            "https://notblockscout.com/api/v2/transactions/0x1",
            "https://blockscout.com.evil.example/x",
            "https://blockscout.com@evil.example/x",
            "https://user:pw@blockscout.com/x",
            "ftp://blockscout.com/x",
            "https://blockscout.com:bad/x",
            "https://blockscout.com/" + "a" * 300,
        ]
        for url in bad:
            with self.assertRaises(Exception, msg=url):
                submit(self.c, self.ag, 0, [url], 100)

    def test_other_chain_subdomain_is_rejected(self):
        for host in ("eth.blockscout.com", "base.blockscout.com", "blockscout.com", "sepolia.basescan.org"):
            with self.assertRaises(Exception, msg=host):
                submit(self.c, self.ag, 0, [f"https://{host}/api/v2/transactions/" + tx_hash(1)], 100)

    def test_internal_and_ip_hosts_are_rejected(self):
        from _bootstrap import create
        c = make_contract()
        for d in ("127.0.0.1", "localhost", "10.0.0.5", "metadata.google.internal", "api.local", "x", "[::1]", "169.254.169.254"):
            out = create(c, allowed_evidence_domains=d)
            self.assertIsInstance(out, dict, d)
            self.assertTrue(out["refunded"], d)

    def test_non_default_port_is_rejected(self):
        with self.assertRaises(Exception):
            submit(self.c, self.ag, 0, ["https://base-sepolia.blockscout.com:8443/api/v2/transactions/" + tx_hash(1)], 100)

    def test_explicit_443_is_accepted(self):
        submit(self.c, self.ag, 0, ["https://base-sepolia.blockscout.com:443/api/v2/transactions/" + tx_hash(1)], 100)

    def test_two_urls_on_one_registrable_domain_are_rejected(self):
        ag = active(self.c, allowed_evidence_domains="base-sepolia.blockscout.com,eth.blockscout.com")
        urls = [url_for(1), "https://eth.blockscout.com/api/v2/transactions/" + tx_hash(1)]
        with self.assertRaises(Exception):
            submit(self.c, ag, 0, urls, 100)
        with self.assertRaises(Exception):
            submit(self.c, self.ag, 0, urls, 100)

    def test_two_urls_on_different_registrable_domains_are_accepted(self):
        out = json.loads(submit(self.c, self.ag, 0, [url_for(1), "https://api.basescan.org/api/v2/transactions/" + tx_hash(1)], 100))
        self.assertEqual(len(out["urls"]), 2)

    def test_duplicate_urls_collapse_to_one(self):
        out = json.loads(submit(self.c, self.ag, 0, [url_for(1), url_for(1)], 100))
        self.assertEqual(out["urls"], [url_for(1)])

    def test_two_source_agreement_needs_two_sources(self):
        ag = active(self.c, min_evidence_sources=2)
        with self.assertRaises(Exception):
            submit(self.c, ag, 0, [url_for(1)], 100)
        submit(self.c, ag, 0, [url_for(1), "https://api.basescan.org/api/v2/transactions/" + tx_hash(1)], 100)

    def test_resubmission_replaces_the_urls(self):
        submit(self.c, self.ag, 0, [url_for(1)], 100)
        out = json.loads(submit(self.c, self.ag, 0, [url_for(2)], 110))
        self.assertEqual(out["urls"], [url_for(2)])
        self.assertEqual(out["attempts"], 2)

    def test_attempts_are_capped(self):
        for n in range(3):
            submit(self.c, self.ag, 0, [url_for(n)], 100 + n)
        with self.assertRaises(Exception):
            submit(self.c, self.ag, 0, [url_for(9)], 200)

    def test_proof_after_the_deadline_is_rejected(self):
        with self.assertRaises(Exception):
            submit(self.c, self.ag, 0, [url_for(1)], PROOF_DEADLINE_0 + 1)

    def test_proof_exactly_at_the_deadline_is_accepted(self):
        submit(self.c, self.ag, 0, [url_for(1)], PROOF_DEADLINE_0)

    def test_each_installment_has_its_own_proof(self):
        submit(self.c, self.ag, 0, [url_for(1)], 100)
        submit(self.c, self.ag, 1, [url_for(2)], 100)
        self.assertEqual(view_of(self.c, self.ag, 1)["urls"], [url_for(2)])

    def test_submission_is_logged(self):
        submit(self.c, self.ag, 0, [url_for(1)], 100)
        self.assertEqual(json.loads(self.c.get_activity(0, 1))[0]["k"], "proof")


class TestVerifyPaid(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)

    def test_on_time_payment(self):
        out = json.loads(prove(self.c, self.ag, 0, 1, FIRST_DUE - 60))
        self.assertEqual(out["status"], "ruled")
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")
        self.assertEqual(out["tx_hash"], tx_hash(1))

    def test_payment_is_recorded_in_the_claim_ledger(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        self.assertEqual(self.c.get_payment_claim(tx_hash(1)), f"{self.ag}:0")

    def test_cure_payment_is_paid_in_cure(self):
        out = json.loads(prove(self.c, self.ag, 0, 1, FIRST_DUE + 100))
        self.assertEqual(out["tier1_ruling"], "PAID_IN_CURE")

    def test_payment_at_the_due_time_is_on_time(self):
        self.assertEqual(json.loads(prove(self.c, self.ag, 0, 1, FIRST_DUE))["tier1_ruling"], "PAID_ON_TIME")

    def test_payment_at_the_end_of_grace_is_cure(self):
        self.assertEqual(json.loads(prove(self.c, self.ag, 0, 1, CURE_END_0))["tier1_ruling"], "PAID_IN_CURE")

    def test_early_payment_before_creation_window_is_not_counted(self):
        set_now(0)
        self.c2 = make_contract()
        ag = active(self.c2)
        submit(self.c2, ag, 0, [url_for(1)], 10)
        set_now(CURE_END_0 + 1)
        out = verify(self.c2, ag, 0, {url_for(1): tx_json(1, -500)})
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")

    def test_overpayment_counts_once(self):
        out = json.loads(prove(self.c, self.ag, 0, 1, FIRST_DUE - 60, raw="500000000"))
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")

    def test_native_coin_installment(self):
        ag = active(self.c, amount_per_installment="0.5 ETH", token_contract="")
        submit(self.c, ag, 0, [url_for(7)], FIRST_DUE - 60)
        out = verify(self.c, ag, 0, {url_for(7): tx_json(7, FIRST_DUE - 70, token=None, native_value=5 * 10 ** 17)})
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")

    def test_appeal_window_opens_after_the_ruling(self):
        out = json.loads(prove(self.c, self.ag, 0, 1, FIRST_DUE - 60))
        self.assertEqual(out["appeal_deadline"], iso(now_offset() + WINDOW))

    def test_evidence_is_frozen_with_a_root(self):
        out = json.loads(prove(self.c, self.ag, 0, 1, FIRST_DUE - 60))
        self.assertEqual(len(out["evidence_content"]), 1)
        self.assertTrue(M._frozen_intact(out["evidence_content"], out["evidence_content_root"]))

    def test_frozen_evidence_holds_facts_not_raw_json(self):
        out = json.loads(prove(self.c, self.ag, 0, 1, FIRST_DUE - 60))
        self.assertNotIn("confirmations", out["evidence_content"][0]["content"])

    def test_counters_follow_the_rulings(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        prove(self.c, self.ag, 1, 2, due(1) + 50)
        stats = json.loads(self.c.get_stats())
        self.assertEqual((stats["proven"], stats["on_time"], stats["cured"]), (2, 1, 1))

    def test_anyone_may_verify(self):
        set_now(100)
        submit(self.c, self.ag, 0, [url_for(1)], FIRST_DUE - 30)
        with explorer({url_for(1): tx_json(1, FIRST_DUE - 60)}):
            as_(PAYEE, self.c, "verify_installment", self.ag, 0)
        self.assertEqual(inst_of(self.c, self.ag, 0)["tier1_ruling"], "PAID_ON_TIME")

    def test_two_sources_both_fetched(self):
        ag = active(self.c, min_evidence_sources=2)
        other = "https://api.basescan.org/api/v2/transactions/" + tx_hash(1)
        submit(self.c, ag, 0, [url_for(1), other], FIRST_DUE - 30)
        out = verify(self.c, ag, 0, {url_for(1): tx_json(1, FIRST_DUE - 60), other: tx_json(1, FIRST_DUE - 60)})
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")
        self.assertEqual(len(out["evidence_content"]), 2)


class TestVerifyNotProven(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)
        submit(self.c, self.ag, 0, [url_for(1)], CURE_END_0 + 5)

    def ruling(self, text):
        return verify(self.c, self.ag, 0, {url_for(1): text}, CURE_END_0 + 6)["tier1_ruling"]

    def test_payment_after_grace_is_not_proven(self):
        self.assertEqual(self.ruling(tx_json(1, CURE_END_0 + 1)), "NOT_PROVEN")

    def test_wrong_payer_is_not_proven(self):
        self.assertEqual(self.ruling(tx_json(1, FIRST_DUE - 10, frm=OTHER_EVM)), "NOT_PROVEN")

    def test_wrong_recipient_is_not_proven(self):
        self.assertEqual(self.ruling(tx_json(1, FIRST_DUE - 10, to=OTHER_EVM)), "NOT_PROVEN")

    def test_wrong_token_contract_is_not_proven(self):
        self.assertEqual(self.ruling(tx_json(1, FIRST_DUE - 10, token=OTHER_TOKEN)), "NOT_PROVEN")

    def test_underpayment_is_not_proven(self):
        self.assertEqual(self.ruling(tx_json(1, FIRST_DUE - 10, raw="99999999")), "NOT_PROVEN")

    def test_failed_transaction_is_not_proven(self):
        self.assertEqual(self.ruling(tx_json(1, FIRST_DUE - 10, status="error")), "NOT_PROVEN")

    def test_reverted_transaction_is_not_proven(self):
        self.assertEqual(self.ruling(tx_json(1, FIRST_DUE - 10, result="reverted")), "NOT_PROVEN")

    def test_native_coin_cannot_pay_a_token_installment(self):
        self.assertEqual(self.ruling(tx_json(1, FIRST_DUE - 10, token=None, native_value=10 ** 30)), "NOT_PROVEN")

    def test_unreachable_page_gives_no_ruling(self):
        with explorer({}):
            set_now(CURE_END_0 + 6)
            with self.assertRaises(Exception):
                as_(STRANGER, self.c, "verify_installment", self.ag, 0)
        self.assertEqual(inst_of(self.c, self.ag, 0)["status"], "submitted")

    def test_transaction_json_must_match_the_hash_in_the_url(self):
        self.assertEqual(self.ruling(tx_json(2, FIRST_DUE - 10)), "NOT_PROVEN")

    def test_html_page_is_not_proven_when_structured_proof_is_required(self):
        self.assertEqual(self.ruling(f"<html>{PAYER_EVM} sent 100 USDC to {RECV}</html>"), "NOT_PROVEN")

    def test_not_proven_keeps_the_proof_window_open_for_resubmission(self):
        self.ruling(tx_json(1, CURE_END_0 + 1))
        out = json.loads(submit(self.c, self.ag, 0, [url_for(2)], CURE_END_0 + 10))
        self.assertEqual(out["status"], "submitted")
        out = verify(self.c, self.ag, 0, {url_for(2): tx_json(2, FIRST_DUE - 10)}, CURE_END_0 + 11)
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")
        self.assertEqual(json.loads(self.c.get_stats())["proven"], 1)

    def test_resubmission_closes_after_the_appeal_window(self):
        self.ruling(tx_json(1, CURE_END_0 + 1))
        with self.assertRaises(Exception):
            submit(self.c, self.ag, 0, [url_for(2)], CURE_END_0 + 6 + WINDOW + 1)


class TestVerifyPreconditions(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)

    def test_nothing_to_verify_without_a_proof(self):
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "verify_installment", self.ag, 0)

    def test_cannot_verify_twice(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "verify_installment", self.ag, 0)

    def test_not_proven_before_the_grace_period_ends_is_premature(self):
        submit(self.c, self.ag, 0, [url_for(1)], 100)
        with explorer({url_for(1): "no such transaction"}):
            with self.assertRaises(Exception):
                as_(STRANGER, self.c, "verify_installment", self.ag, 0)
        self.assertEqual(inst_of(self.c, self.ag, 0)["status"], "submitted")

    def test_premature_attempt_leaves_the_proof_correctable(self):
        submit(self.c, self.ag, 0, [url_for(1)], 100)
        with explorer({url_for(1): "no such transaction"}):
            with self.assertRaises(Exception):
                as_(STRANGER, self.c, "verify_installment", self.ag, 0)
        submit(self.c, self.ag, 0, [url_for(2)], 110)
        out = verify(self.c, self.ag, 0, {url_for(2): tx_json(2, 50)}, 120)
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")

    def test_index_out_of_range(self):
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "verify_installment", self.ag, 3)

    def test_settled_agreement_cannot_be_verified(self):
        ag = active(self.c)
        submit(self.c, ag, 0, [url_for(1)], 100)
        set_now(due(2) + GRACE + WINDOW + 1)
        as_(STRANGER, self.c, "expire_unverified", ag, 0)
        as_(STRANGER, self.c, "settle_agreement", ag)
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "verify_installment", ag, 0)


class TestPaymentClaims(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)
        self.other = active(self.c)

    def test_one_transaction_cannot_settle_two_installments(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        submit(self.c, self.ag, 1, [url_for(1)], FIRST_DUE + 100)
        out = verify(self.c, self.ag, 1, {url_for(1): tx_json(1, FIRST_DUE + 90)}, due(1) + GRACE + 1)
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")
        self.assertIn("already used", out["tier1_reasoning"])

    def test_one_transaction_cannot_settle_two_agreements(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        other = self.other
        submit(self.c, other, 0, [url_for(1)], FIRST_DUE - 30)
        out = verify(self.c, other, 0, {url_for(1): tx_json(1, FIRST_DUE - 60)}, CURE_END_0 + 1)
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")

    def test_a_second_unclaimed_transaction_still_proves(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        other = self.other
        a, b = url_for(1), url_for(2)
        submit(self.c, other, 0, [a, "https://api.basescan.org/api/v2/transactions/" + tx_hash(2)], FIRST_DUE - 30)
        out = verify(self.c, other, 0, {a: tx_json(1, FIRST_DUE - 60),
                                         "https://api.basescan.org/api/v2/transactions/" + tx_hash(2): tx_json(2, FIRST_DUE - 50)}, CURE_END_0 + 1)
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")
        self.assertEqual(out["tx_hash"], tx_hash(2))

    def test_the_same_installment_may_reuse_its_own_claim(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        self.assertEqual(self.c.get_payment_claim(tx_hash(1)), f"{self.ag}:0")
        self.assertEqual(self.c.get_payment_claim(tx_hash(99)), "")

    def test_claim_lookup_is_case_insensitive(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        self.assertEqual(self.c.get_payment_claim(tx_hash(1).upper().replace("0X", "0x")), f"{self.ag}:0")


class TestPaymentWindows(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)

    def test_a_payment_in_the_previous_window_does_not_prove_the_next_installment(self):
        submit(self.c, self.ag, 1, [url_for(1)], FIRST_DUE - 30)
        out = verify(self.c, self.ag, 1, {url_for(1): tx_json(1, FIRST_DUE - 60)}, due(1) + GRACE + 1)
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")

    def test_a_payment_after_the_previous_due_time_proves_the_next_installment(self):
        out = json.loads(prove(self.c, self.ag, 1, 1, FIRST_DUE + GRACE + 50))
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")

    def test_payment_exactly_at_the_previous_due_time_belongs_to_the_previous_installment(self):
        submit(self.c, self.ag, 1, [url_for(1)], FIRST_DUE + 5)
        out = verify(self.c, self.ag, 1, {url_for(1): tx_json(1, FIRST_DUE)}, due(1) + GRACE + 1)
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")

    def test_last_installment_cure(self):
        out = json.loads(prove(self.c, self.ag, 2, 1, due(2) + 10))
        self.assertEqual(out["tier1_ruling"], "PAID_IN_CURE")


class TestConsensusFailures(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)
        submit(self.c, self.ag, 0, [url_for(1)], FIRST_DUE - 30)

    def test_validator_disagreement_leaves_the_installment_submitted(self):
        with explorer({url_for(1): tx_json(1, FIRST_DUE - 60)}), patch.object(M, "_tier1_agree", return_value=False):
            with self.assertRaises(Exception):
                as_(STRANGER, self.c, "verify_installment", self.ag, 0)
        self.assertEqual(inst_of(self.c, self.ag, 0)["status"], "submitted")
        self.assertEqual(self.c.get_payment_claim(tx_hash(1)), "")

    def test_fetch_machinery_failure_is_returned_as_a_value_and_reverts_cleanly(self):
        with explorer({}), patch.object(M, "_gather_pages", side_effect=RuntimeError("boom")):
            with self.assertRaises(Exception):
                as_(STRANGER, self.c, "verify_installment", self.ag, 0)
        self.assertEqual(inst_of(self.c, self.ag, 0)["status"], "submitted")

    def test_tier1_run_never_raises(self):
        with patch.object(M, "_gather_pages", side_effect=ValueError("x")):
            self.assertEqual(M._tier1_run([url_for(1)], {"recv": RECV, "payer": PAYER_EVM}), {"error": "ValueError"})

    def test_a_forged_leader_result_is_rejected_by_the_validator(self):
        pages = {url_for(1): tx_json(1, FIRST_DUE - 60)}
        cfg = self.c._cfg(ag_of(self.c, self.ag), 0)
        with explorer(pages):
            honest = M._tier1_run([url_for(1)], cfg)
        forged = dict(honest, ruling_pre="PAID_IN_CURE")
        with explorer(pages):
            self.assertFalse(M._tier1_agree(forged, M._tier1_run([url_for(1)], cfg)))

    def test_doctored_frozen_pages_are_rejected_by_the_validator(self):
        pages = {url_for(1): tx_json(1, FIRST_DUE - 60)}
        cfg = self.c._cfg(ag_of(self.c, self.ag), 0)
        with explorer(pages):
            honest = M._tier1_run([url_for(1)], cfg)
            mine = M._tier1_run([url_for(1)], cfg)
        honest["frozen"][0]["content"] = "doctored"
        self.assertFalse(M._tier1_agree(honest, mine))


class TestExpireUnverified(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)
        submit(self.c, self.ag, 0, [url_for(1)], 100)

    def test_too_early(self):
        set_now(CURE_END_0 + 3 * WINDOW)
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "expire_unverified", self.ag, 0)

    def test_closes_as_not_proven_after_the_recovery_period(self):
        set_now(CURE_END_0 + 3 * WINDOW + 1)
        out = json.loads(as_(STRANGER, self.c, "expire_unverified", self.ag, 0))
        self.assertEqual((out["status"], out["final_ruling"]), ("final", "NOT_PROVEN"))

    def test_a_proof_that_never_reaches_consensus_does_not_save_the_payer(self):
        url = "https://base-sepolia.blockscout.com/api/v2/addresses/" + RECV + "/transactions"
        c = make_contract()
        ag = active(c, require_structured_proof=False)
        submit(c, ag, 0, [url], CURE_END_0 + 5)
        calls = [0]

        def live(u, mode="text"):
            calls[0] += 1
            return f"{RECV} latest block {calls[0]}"
        for _ in range(3):
            with patch.object(gl.nondet.web, "get", side_effect=lambda u, **k: gl.nondet.web.Response(200, {}, live(u).encode())):
                with self.assertRaises(Exception):
                    as_(STRANGER, c, "verify_installment", ag, 0)
        set_now(CURE_END_0 + 5 + 3 * WINDOW + 1)
        self.assertEqual(json.loads(as_(STRANGER, c, "expire_unverified", ag, 0))["final_ruling"], "NOT_PROVEN")

    def test_changing_non_transaction_pages_cannot_stall_a_structured_agreement(self):
        url = "https://base-sepolia.blockscout.com/api/v2/addresses/" + RECV + "/transactions"
        with self.assertRaises(Exception):
            submit(self.c, self.ag, 1, [url], due(1) + GRACE + 5)
        submit(self.c, self.ag, 1, [url_for(9)], due(1) + GRACE + 5)
        calls = [0]

        def live(u, mode="text"):
            calls[0] += 1
            return f'{{"items": [], "note": "{RECV} block {calls[0]}"}}'
        with patch.object(gl.nondet.web, "get", side_effect=lambda u, **k: gl.nondet.web.Response(200, {}, live(u).encode())):
            out = json.loads(as_(STRANGER, self.c, "verify_installment", self.ag, 1))
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")

    def test_only_for_submitted_installments(self):
        set_now(CURE_END_0 + 3 * WINDOW + 1)
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "expire_unverified", self.ag, 1)


if __name__ == "__main__":
    unittest.main()
