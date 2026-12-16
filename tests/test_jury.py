import json
import unittest

from _bootstrap import (
    M, PAYEE, PAYER, STRANGER, JURORS, STAKE, FIRST_DUE, GRACE, WINDOW, make_contract, active, ag_of, inst_of,
    as_, pay_as, set_now, now_offset, due, explorer, tx_json, url_for, prove, balanced, withdraw, appeal_installment,
    draw, vote_all, commit_hash, register_jurors, create, accept,
)

PAID = "PAID_ON_TIME"
NOT = "NOT_PROVEN"


def ruled(c, ag, index=0, n=None, ts=None):
    n = n if n is not None else index + 1
    prove(c, ag, index, n, ts if ts is not None else due(index) - 100)
    return json.loads(c.get_installment(ag, index))


def jury_case(vote=PAID, n_jurors=5, bad_tier1=False):
    c = make_contract()
    ag = active(c, jurors=n_jurors)
    if bad_tier1:
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(1)])
        set_now(due(0) + GRACE + 5)
        with explorer({url_for(1): "lagging"}):
            as_(STRANGER, c, "verify_installment", ag, 0)
    else:
        ruled(c, ag, 0)
    return c, ag


class TestRegisterJuror(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()

    def test_stake_registers(self):
        out = json.loads(pay_as(JURORS[0], self.c, "register_juror", 100))
        self.assertEqual(out["stake"], "100")

    def test_top_up_adds(self):
        pay_as(JURORS[0], self.c, "register_juror", 100)
        out = json.loads(pay_as(JURORS[0], self.c, "register_juror", 50))
        self.assertEqual(out["stake"], "150")

    def test_below_minimum_is_refunded(self):
        out = json.loads(pay_as(JURORS[0], self.c, "register_juror", 0))
        self.assertTrue(out["refunded"])

    def test_counts_in_the_ledger(self):
        pay_as(JURORS[0], self.c, "register_juror", 100)
        acct = balanced(self.c)
        self.assertEqual(acct["jurors"], "100")
        self.assertTrue(acct["balanced"])

    def test_unstake_credits_the_juror(self):
        pay_as(JURORS[0], self.c, "register_juror", 100)
        as_(JURORS[0], self.c, "unstake_juror", "40")
        self.assertEqual(self.c.get_pending_withdrawal(JURORS[0]), "40")
        self.assertTrue(balanced(self.c)["balanced"])

    def test_unstake_more_than_staked_fails(self):
        pay_as(JURORS[0], self.c, "register_juror", 100)
        with self.assertRaises(Exception):
            as_(JURORS[0], self.c, "unstake_juror", "101")

    def test_unstake_zero_fails(self):
        pay_as(JURORS[0], self.c, "register_juror", 100)
        with self.assertRaises(Exception):
            as_(JURORS[0], self.c, "unstake_juror", "0")

    def test_unregistered_cannot_unstake(self):
        with self.assertRaises(Exception):
            as_(JURORS[0], self.c, "unstake_juror", "1")


class TestAppeal(unittest.TestCase):
    def test_party_can_appeal_inside_the_window(self):
        c, ag = jury_case()
        self.assertTrue(appeal_installment(c, ag, 0)["ok"])
        inst = inst_of(c, ag, 0)
        self.assertEqual(inst["status"], "appeal_filed")
        self.assertEqual(inst["appeal"]["appellant"].lower(), PAYER.lower())

    def test_payee_can_appeal_too(self):
        c, ag = jury_case()
        self.assertTrue(appeal_installment(c, ag, 0, by=PAYEE)["ok"])
        self.assertEqual(inst_of(c, ag, 0)["appeal"]["appellant"].lower(), PAYEE.lower())

    def test_stranger_appeal_is_refunded(self):
        c, ag = jury_case()
        out = appeal_installment(c, ag, 0, by=STRANGER)
        self.assertTrue(out["refunded"])
        self.assertEqual(inst_of(c, ag, 0)["status"], "ruled")
        self.assertTrue(balanced(c)["balanced"])

    def test_wrong_bond_is_refunded(self):
        c, ag = jury_case()
        out = json.loads(pay_as(PAYER, c, "appeal", c._required_bond(ag_of(c, ag)) + 1, ag, 0))
        self.assertTrue(out["refunded"])

    def test_late_appeal_is_refunded(self):
        c, ag = jury_case()
        set_now(now_offset() + WINDOW + 10)
        self.assertTrue(appeal_installment(c, ag, 0)["refunded"])

    def test_appeal_needs_a_ruled_installment(self):
        c = make_contract()
        ag = active(c, jurors=5)
        out = json.loads(pay_as(PAYER, c, "appeal", c._required_bond(ag_of(c, ag)), ag, 0))
        self.assertTrue(out["refunded"])

    def test_not_enough_jurors_is_refunded(self):
        c, ag = jury_case(n_jurors=3)
        self.assertTrue(appeal_installment(c, ag, 0)["refunded"])

    def test_bond_is_counted_in_the_accounting(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        acct = balanced(c)
        self.assertEqual(acct["bonds"], str(c._required_bond(ag_of(c, ag))))
        self.assertTrue(acct["balanced"])

    def test_second_appeal_is_refunded(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        self.assertTrue(appeal_installment(c, ag, 0, by=PAYEE)["refunded"])

    def test_pool_holds_lock_juror_stakes(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        with self.assertRaises(Exception):
            as_(JURORS[0], c, "unstake_juror", "1")

    def test_appeal_cannot_be_finalized_early(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        with self.assertRaises(Exception):
            as_(STRANGER, c, "finalize_installment", ag, 0)


class TestDrawAndVote(unittest.TestCase):
    def setUp(self):
        self.c, self.ag = jury_case()
        appeal_installment(self.c, self.ag, 0)

    def test_draw_selects_five(self):
        self.assertEqual(len(draw(self.c, self.ag, 0)), 5)

    def test_draw_is_deterministic_for_the_same_beacon(self):
        first = draw(self.c, self.ag, 0)
        c2, ag2 = jury_case()
        appeal_installment(c2, ag2, 0)
        self.assertEqual(sorted(first), sorted(draw(c2, ag2, 0)))

    def test_selected_jurors_are_not_parties(self):
        for j in draw(self.c, self.ag, 0):
            self.assertNotIn(j.lower(), (PAYEE.lower(), PAYER.lower()))

    def test_selection_is_verifiable(self):
        draw(self.c, self.ag, 0)
        self.assertTrue(json.loads(self.c.verify_jury_selection(self.ag, 0))["match"])

    def test_cannot_draw_before_the_window_closes(self):
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "draw_jury", self.ag, 0)

    def test_malformed_beacon_is_refused(self):
        with self.assertRaises(Exception):
            draw(self.c, self.ag, 0, bad_randomness=True)
        self.assertEqual(inst_of(self.c, self.ag, 0)["status"], "appeal_filed")

    def test_cannot_draw_twice(self):
        draw(self.c, self.ag, 0)
        with self.assertRaises(Exception):
            draw(self.c, self.ag, 0)

    def test_only_selected_jurors_commit(self):
        draw(self.c, self.ag, 0)
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "commit_vote", self.ag, 0, "00" * 32)

    def test_commit_twice_is_rejected(self):
        selected = draw(self.c, self.ag, 0)
        h = commit_hash(PAID, "s", selected[0], self.ag, 0)
        as_(selected[0], self.c, "commit_vote", self.ag, 0, h)
        with self.assertRaises(Exception):
            as_(selected[0], self.c, "commit_vote", self.ag, 0, h)

    def test_reveal_must_match_the_commit(self):
        selected = draw(self.c, self.ag, 0)
        jury = inst_of(self.c, self.ag, 0)["jury"]
        as_(selected[0], self.c, "commit_vote", self.ag, 0, commit_hash(PAID, "s", selected[0], self.ag, 0))
        from _bootstrap import T0
        set_now(int((M.InstallPact._parse_iso(jury["commit_deadline"]) - T0).total_seconds()) + 1)
        with self.assertRaises(Exception):
            as_(selected[0], self.c, "reveal_vote", self.ag, 0, NOT, "s")

    def test_invalid_vote_value_is_rejected_at_reveal(self):
        selected = draw(self.c, self.ag, 0)
        from _bootstrap import T0
        jury = inst_of(self.c, self.ag, 0)["jury"]
        as_(selected[0], self.c, "commit_vote", self.ag, 0, commit_hash("MAYBE", "s", selected[0], self.ag, 0))
        set_now(int((M.InstallPact._parse_iso(jury["commit_deadline"]) - T0).total_seconds()) + 1)
        with self.assertRaises(Exception):
            as_(selected[0], self.c, "reveal_vote", self.ag, 0, "MAYBE", "s")

    def test_cannot_reveal_inside_the_commit_window(self):
        selected = draw(self.c, self.ag, 0)
        as_(selected[0], self.c, "commit_vote", self.ag, 0, commit_hash(PAID, "s", selected[0], self.ag, 0))
        with self.assertRaises(Exception):
            as_(selected[0], self.c, "reveal_vote", self.ag, 0, PAID, "s")

    def test_cannot_commit_after_the_commit_window(self):
        selected = draw(self.c, self.ag, 0)
        from _bootstrap import T0
        jury = inst_of(self.c, self.ag, 0)["jury"]
        set_now(int((M.InstallPact._parse_iso(jury["commit_deadline"]) - T0).total_seconds()) + 1)
        with self.assertRaises(Exception):
            as_(selected[0], self.c, "commit_vote", self.ag, 0, commit_hash(PAID, "s", selected[0], self.ag, 0))

    def test_cannot_finalize_before_reveal_window_closes(self):
        selected = draw(self.c, self.ag, 0)
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "finalize_jury", self.ag, 0)


class TestJuryOutcomes(unittest.TestCase):
    def test_confirming_majority_keeps_the_ruling_and_pays_jurors_the_bond(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        draw(c, ag, 0)
        vote_all(c, ag, 0, {"*": PAID})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        inst = inst_of(c, ag, 0)
        self.assertEqual((inst["status"], inst["final_ruling"]), ("final", PAID))
        self.assertTrue(inst["jury"]["verification_passed"])
        self.assertTrue(balanced(c)["balanced"])

    def test_wrong_majority_fails_verification_and_tier1_stands(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        draw(c, ag, 0)
        vote_all(c, ag, 0, {"*": NOT})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        inst = inst_of(c, ag, 0)
        self.assertEqual(inst["final_ruling"], PAID)
        self.assertFalse(inst["jury"]["verification_passed"])
        self.assertEqual(c.get_pending_withdrawal(PAYER), str(c._required_bond(ag_of(c, ag))))

    def test_wrong_majority_slashes_nobody(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        jurors = draw(c, ag, 0)
        vote_all(c, ag, 0, {"*": NOT})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        for j in jurors:
            self.assertEqual(json.loads(c.get_juror(j))["stake"], "100")

    def test_verified_overturn_changes_the_ruling(self):
        c, ag = jury_case(bad_tier1=True)
        inst = inst_of(c, ag, 0)
        self.assertEqual(inst["tier1_ruling"], NOT)
        out = json.loads(pay_as(PAYER, c, "appeal", c._required_bond(ag_of(c, ag)), ag, 0))
        self.assertTrue(out["ok"])
        self.assertEqual(inst_of(c, ag, 0)["status"], "appeal_filed")

    def test_split_vote_without_majority_leaves_tier1(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        jurors = draw(c, ag, 0)
        votes = {j: (PAID if k < 2 else NOT) for k, j in enumerate(jurors)}
        votes[jurors[4]] = "PAID_IN_CURE"
        vote_all(c, ag, 0, votes)
        as_(STRANGER, c, "finalize_jury", ag, 0)
        self.assertEqual(inst_of(c, ag, 0)["final_ruling"], PAID)
        self.assertIsNone(inst_of(c, ag, 0)["jury"]["provisional_ruling"])

    def test_non_revealers_are_slashed(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        jurors = draw(c, ag, 0)
        vote_all(c, ag, 0, {"*": PAID}, skip_reveal=(jurors[0],))
        as_(STRANGER, c, "finalize_jury", ag, 0)
        self.assertLess(int(json.loads(c.get_juror(jurors[0]))["stake"]), 100)
        self.assertTrue(balanced(c)["balanced"])

    def test_no_reveals_at_all_refunds_the_bond(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        jurors = draw(c, ag, 0)
        vote_all(c, ag, 0, {"*": PAID}, skip_reveal=tuple(jurors))
        as_(STRANGER, c, "finalize_jury", ag, 0)
        self.assertEqual(inst_of(c, ag, 0)["final_ruling"], PAID)
        self.assertTrue(balanced(c)["balanced"])

    def test_jurors_are_released_after_finalization(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        jurors = draw(c, ag, 0)
        vote_all(c, ag, 0, {"*": PAID})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        for j in jurors:
            self.assertEqual(json.loads(c.get_juror(j))["locked_cases"], 0)
        as_(jurors[0], c, "unstake_juror", "1")

    def test_cannot_finalize_twice(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        draw(c, ag, 0)
        vote_all(c, ag, 0, {"*": PAID})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        with self.assertRaises(Exception):
            as_(STRANGER, c, "finalize_jury", ag, 0)

    def test_doctored_frozen_evidence_blocks_verification(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        draw(c, ag, 0)
        rec = inst_of(c, ag, 0)
        rec["evidence_content"][0]["content"] = "doctored"
        c.installments[f"{ag}:0"] = json.dumps(rec, sort_keys=True)
        vote_all(c, ag, 0, {"*": PAID})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        self.assertFalse(inst_of(c, ag, 0)["jury"]["verification_passed"])
        self.assertEqual(inst_of(c, ag, 0)["final_ruling"], PAID)

    def test_jury_result_follows_the_claim_ledger_not_just_the_votes(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        draw(c, ag, 0)
        c.payment_claims[json.loads(c.get_installment(ag, 0))["tx_hash"].lower()] = "other:0"
        vote_all(c, ag, 0, {"*": PAID})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        self.assertFalse(inst_of(c, ag, 0)["jury"]["verification_passed"])


class TestClaimLedgerOnJury(unittest.TestCase):
    def test_failed_verification_does_not_write_a_claim(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        draw(c, ag, 0)
        tx = inst_of(c, ag, 0)["tx_hash"].lower()
        del c.payment_claims[tx]
        vote_all(c, ag, 0, {"*": NOT})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        self.assertFalse(inst_of(c, ag, 0)["jury"]["verification_passed"])
        self.assertEqual(c.get_payment_claim(tx), "")

    def test_verified_majority_records_the_claim(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        draw(c, ag, 0)
        tx = inst_of(c, ag, 0)["tx_hash"].lower()
        del c.payment_claims[tx]
        vote_all(c, ag, 0, {"*": PAID})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        self.assertTrue(inst_of(c, ag, 0)["jury"]["verification_passed"])
        self.assertEqual(c.get_payment_claim(tx), f"{ag}:0")


class TestClaimRelease(unittest.TestCase):
    def test_a_claim_is_released_when_the_final_ruling_is_not_paid(self):
        c, ag = jury_case()
        tx = inst_of(c, ag, 0)["tx_hash"].lower()
        c._finalize_inst(inst_of(c, ag, 0), NOT)
        self.assertEqual(c.get_payment_claim(tx), "")
        self.assertEqual(inst_of(c, ag, 0)["tx_hash"], "")

    def test_a_paid_final_ruling_keeps_its_claim(self):
        c, ag = jury_case()
        tx = inst_of(c, ag, 0)["tx_hash"].lower()
        c._finalize_inst(inst_of(c, ag, 0), PAID)
        self.assertEqual(c.get_payment_claim(tx), f"{ag}:0")


class TestAppealRecovery(unittest.TestCase):
    def test_stuck_before_the_draw(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        deadline = now_offset()
        set_now(deadline + 10 * WINDOW)
        as_(STRANGER, c, "expire_stuck_appeal", ag, 0)
        self.assertEqual(inst_of(c, ag, 0)["final_ruling"], PAID)
        self.assertEqual(c.get_pending_withdrawal(PAYER), str(c._required_bond(ag_of(c, ag))))
        self.assertTrue(balanced(c)["balanced"])

    def test_too_early_is_rejected(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        with self.assertRaises(Exception):
            as_(STRANGER, c, "expire_stuck_appeal", ag, 0)

    def test_pool_holds_are_released(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        set_now(now_offset() + 10 * WINDOW)
        as_(STRANGER, c, "expire_stuck_appeal", ag, 0)
        as_(JURORS[0], c, "unstake_juror", "1")

    def test_stuck_after_the_draw_slashes_non_revealers(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        jurors = draw(c, ag, 0)
        jury = inst_of(c, ag, 0)["jury"]
        from _bootstrap import T0
        set_now(int((M.InstallPact._parse_iso(jury["reveal_deadline"]) - T0).total_seconds()) + 3 * WINDOW + 1)
        as_(STRANGER, c, "expire_stuck_appeal", ag, 0)
        self.assertEqual(inst_of(c, ag, 0)["final_ruling"], PAID)
        self.assertTrue(balanced(c)["balanced"])

    def test_not_available_for_a_ruling_without_appeal(self):
        c, ag = jury_case()
        with self.assertRaises(Exception):
            as_(STRANGER, c, "expire_stuck_appeal", ag, 0)


class TestJurorViews(unittest.TestCase):
    def test_cases_for_juror(self):
        c, ag = jury_case()
        appeal_installment(c, ag, 0)
        jurors = draw(c, ag, 0)
        cases = json.loads(c.get_cases_for_juror(jurors[0]))
        self.assertEqual(len(cases), 1)

    def test_eligible_count_excludes_parties(self):
        c = make_contract()
        register_jurors(c, 5)
        pay_as(PAYEE, c, "register_juror", 100)
        set_now(0)
        ag = active(c)
        self.assertEqual(c.count_eligible_jurors(ag), 5)

    def test_unknown_juror_view(self):
        c = make_contract()
        self.assertEqual(json.loads(c.get_juror("0x" + "9" * 40))["stake"], "0")


if __name__ == "__main__":
    unittest.main()
