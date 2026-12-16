import json
import unittest

from _bootstrap import (
    M, PAYEE, PAYER, STRANGER, RECV, PAYER_EVM, STAKE, FIRST_DUE, GRACE, WINDOW, make_contract, active, ag_of, inst_of,
    as_, set_now, due, explorer, tx_json, url_for, prove, balanced, withdraw, finalize_all, create, accept, pay_as,
)

TEXT_URL = "https://api.basescan.org/address/" + RECV
PAGE = f"Transfer: {PAYER_EVM} sent 100 USDC to {RECV} successfully"


def text_agreement(c, **over):
    return active(c, require_structured_proof=False, **over)


def run_text(c, ag, i, page, llm, at):
    as_(PAYER, c, "submit_proof", ag, i, [TEXT_URL])
    set_now(at)
    with explorer({TEXT_URL: page}, llm=llm):
        return json.loads(as_(STRANGER, c, "verify_installment", ag, i))


class TestTextPath(unittest.TestCase):
    """Text pages are advisory only: they can never prove an on-chain payment."""

    def setUp(self):
        self.c = make_contract()
        self.ag = text_agreement(self.c)

    def test_model_on_time_is_advisory_only(self):
        out = run_text(self.c, self.ag, 0, PAGE, {"paid_within": "on_time", "reasoning": "ok"}, FIRST_DUE + GRACE + 5)
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")
        self.assertIn("Advisory only", out["tier1_reasoning"])

    def test_model_cure_is_advisory_only(self):
        out = run_text(self.c, self.ag, 0, PAGE, {"paid_within": "cure", "reasoning": "late"}, FIRST_DUE + GRACE + 5)
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")

    def test_text_alone_is_premature_inside_the_window(self):
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [TEXT_URL])
        set_now(FIRST_DUE - 30)
        with explorer({TEXT_URL: PAGE}, llm={"paid_within": "on_time"}):
            with self.assertRaises(Exception):
                as_(STRANGER, self.c, "verify_installment", self.ag, 0)

    def test_model_none_is_not_proven(self):
        out = run_text(self.c, self.ag, 0, PAGE, {"paid_within": "none", "reasoning": "no"}, FIRST_DUE + GRACE + 5)
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")

    def test_gate_blocks_the_model_without_the_payer_address(self):
        calls = []
        from unittest.mock import patch
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [TEXT_URL])
        set_now(FIRST_DUE + GRACE + 5)
        with explorer({TEXT_URL: f"Someone sent 100 USDC to {RECV}"}), \
                patch.object(M.gl.nondet, "exec_prompt", side_effect=lambda *a, **k: calls.append(1) or {}):
            out = json.loads(as_(STRANGER, self.c, "verify_installment", self.ag, 0))
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")
        self.assertEqual(calls, [])

    def test_garbage_model_answer_is_not_a_paid_verdict(self):
        for llm in ({"paid_within": "maybe"}, {}, "nonsense", None):
            c = make_contract()
            ag = text_agreement(c)
            out = run_text(c, ag, 0, PAGE, llm, FIRST_DUE + GRACE + 5)
            self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")

    def test_model_exception_is_caught(self):
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [TEXT_URL])
        set_now(FIRST_DUE + GRACE + 5)
        from unittest.mock import patch
        with explorer({TEXT_URL: PAGE}), patch.object(M.gl.nondet, "exec_prompt", side_effect=RuntimeError("down")):
            out = json.loads(as_(STRANGER, self.c, "verify_installment", self.ag, 0))
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")

    def test_only_the_leader_asks_the_model(self):
        calls = []
        from unittest.mock import patch
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [TEXT_URL])
        set_now(FIRST_DUE + GRACE + 5)
        with explorer({TEXT_URL: PAGE}), \
                patch.object(M.gl.nondet, "exec_prompt", side_effect=lambda *a, **k: calls.append(1) or {"paid_within": "on_time"}):
            as_(STRANGER, self.c, "verify_installment", self.ag, 0)
        self.assertEqual(len(calls), 1)

    def test_structured_agreements_refuse_text_pages(self):
        c = make_contract()
        ag = active(c)
        with self.assertRaises(Exception):
            as_(PAYER, c, "submit_proof", ag, 0, [TEXT_URL])

    def test_structured_agreements_never_ask_the_model(self):
        c = make_contract()
        ag = active(c)
        calls = []
        from unittest.mock import patch
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(1)])
        set_now(FIRST_DUE + GRACE + 5)
        with explorer({url_for(1): PAGE}), \
                patch.object(M.gl.nondet, "exec_prompt", side_effect=lambda *a, **k: calls.append(1) or {}):
            out = json.loads(as_(STRANGER, c, "verify_installment", ag, 0))
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")
        self.assertEqual(calls, [])

    def test_a_structured_transaction_still_proves_on_a_text_agreement(self):
        url = url_for(1)
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url])
        set_now(FIRST_DUE - 20)
        with explorer({url: tx_json(1, FIRST_DUE - 60)}, llm={"paid_within": "none"}):
            out = json.loads(as_(STRANGER, self.c, "verify_installment", self.ag, 0))
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")

    def test_prompt_marks_the_evidence_as_untrusted(self):
        seen = []
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [TEXT_URL])
        set_now(FIRST_DUE + GRACE + 5)
        from unittest.mock import patch

        def spy(prompt, response_format="json"):
            seen.append(prompt)
            return {"paid_within": "none"}
        with explorer({TEXT_URL: PAGE}), patch.object(M.gl.nondet, "exec_prompt", side_effect=spy):
            as_(STRANGER, self.c, "verify_installment", self.ag, 0)
        self.assertTrue(seen)
        self.assertIn("UNTRUSTED", seen[0])


class TestViews(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)

    def test_get_agreement_fields(self):
        ag = ag_of(self.c, self.ag)
        for key in ("agreement_id", "payee", "payer", "status", "stake_amount", "installment_count", "window_seconds"):
            self.assertIn(key, ag)

    def test_unknown_agreement_raises(self):
        with self.assertRaises(Exception):
            self.c.get_agreement("ag_99")

    def test_schedule_has_every_installment(self):
        rows = json.loads(self.c.get_schedule(self.ag))
        self.assertEqual(len(rows), 3)
        self.assertEqual([r["index"] for r in rows], [0, 1, 2])

    def test_schedule_times_follow_the_interval(self):
        rows = json.loads(self.c.get_schedule(self.ag))
        self.assertLess(rows[0]["due"], rows[1]["due"])

    def test_installment_index_is_range_checked(self):
        with self.assertRaises(Exception):
            self.c.get_installment(self.ag, 3)

    def test_list_agreements_is_newest_first(self):
        b = active(self.c)
        rows = json.loads(self.c.list_agreements(0, 10))
        self.assertEqual([r["agreement_id"] for r in rows][:2], [b, self.ag])

    def test_list_agreements_paging(self):
        active(self.c)
        self.assertEqual(len(json.loads(self.c.list_agreements(0, 1))), 1)
        self.assertEqual(len(json.loads(self.c.list_agreements(1, 10))), 1)

    def test_list_reports_progress(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        row = json.loads(self.c.list_agreements(0, 5))[0]
        self.assertEqual(row["proven"], 1)
        self.assertIsNotNone(row["next_due"])

    def test_total_agreements(self):
        self.assertEqual(self.c.total_agreements(), 1)

    def test_stats_start_consistent(self):
        stats = json.loads(self.c.get_stats())
        self.assertEqual((stats["agreements"], stats["active"], stats["settled"]), (1, 1, 0))
        self.assertEqual(stats["escrow"], str(2 * STAKE))

    def test_activity_is_newest_first_and_capped(self):
        rows = json.loads(self.c.get_activity(0, 100))
        self.assertLessEqual(len(rows), 40)
        self.assertEqual(rows[0]["k"], "accepted")

    def test_activity_offset(self):
        self.assertEqual(len(json.loads(self.c.get_activity(1, 10))), len(json.loads(self.c.get_activity(0, 10))) - 1)

    def test_config_exposes_the_limits(self):
        cfg = json.loads(self.c.get_config())
        self.assertEqual(cfg["jury_size"], 5)
        self.assertEqual(cfg["max_installments"], 12)

    def test_pending_withdrawal_defaults_to_zero(self):
        self.assertEqual(self.c.get_pending_withdrawal(STRANGER), "0")

    def test_contract_balance_view(self):
        self.assertEqual(int(self.c.get_contract_balance()), 2 * STAKE)


class TestWithdrawAndAccounting(unittest.TestCase):
    def test_withdraw_without_balance_raises(self):
        c = make_contract()
        with self.assertRaises(Exception):
            as_(STRANGER, c, "withdraw")

    def test_withdraw_pays_and_clears(self):
        c = make_contract()
        ag = create(c)
        as_(PAYEE, c, "cancel_agreement", ag)
        self.assertEqual(withdraw(c, PAYEE), STAKE)
        self.assertEqual(c.get_pending_withdrawal(PAYEE), "0")
        with self.assertRaises(Exception):
            as_(PAYEE, c, "withdraw")

    def test_refunds_do_not_break_the_invariant(self):
        c = make_contract()
        pay_as(PAYEE, c, "register_juror", 0)
        out = json.loads(pay_as(PAYEE, c, "create_agreement", STAKE, payer=PAYEE, terms="x", receiving_address=RECV,
                                payer_address=PAYER_EVM, amount_per_installment="1 USDC", installment_count=3,
                                first_due_iso="2030-01-01T00:00:00Z", interval_seconds=3600, grace_seconds=600,
                                window_seconds=600, allowed_evidence_domains="base.blockscout.com", token_contract="",
                                cure_penalty_bps=0, min_evidence_sources=1, require_structured_proof=True))
        self.assertTrue(out["refunded"])
        self.assertTrue(balanced(c)["balanced"])
        self.assertEqual(c.get_pending_withdrawal(PAYEE), str(STAKE))

    def test_cancelled_agreement_is_counted(self):
        c = make_contract()
        ag = create(c)
        as_(PAYEE, c, "cancel_agreement", ag)
        self.assertEqual(json.loads(c.get_stats())["cancelled"], 1)

    def test_every_stage_of_a_full_cycle_balances(self):
        c = make_contract()
        ag = active(c, jurors=5)
        for i in range(3):
            prove(c, ag, i, i + 1, due(i) - 100)
            self.assertTrue(balanced(c)["balanced"])
        finalize_all(c, ag)
        set_now(due(2))
        as_(STRANGER, c, "settle_agreement", ag)
        for who in (PAYEE, PAYER):
            withdraw(c, who)
        acct = balanced(c)
        self.assertTrue(acct["balanced"])
        self.assertEqual(acct["jurors"], "500")


if __name__ == "__main__":
    unittest.main()
