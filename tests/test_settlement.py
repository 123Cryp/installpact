import json
import unittest

from _bootstrap import (
    M, PAYEE, PAYER, STRANGER, STAKE, FIRST_DUE, INTERVAL, GRACE, WINDOW, make_contract, active, ag_of, inst_of,
    as_, set_now, due, explorer, tx_json, url_for, prove, balanced, withdraw, finalize_all,
)

LAST_DEADLINE = lambda n: due(n - 1) + GRACE + WINDOW


def force(c, ag, i, ruling, status="final"):
    """Write an installment record straight into storage (a unit-level way to
    reach every combination of final states)."""
    inst = c._new_inst(ag, i)
    inst["status"] = status
    if status == "final":
        inst["final_ruling"] = ruling
    else:
        inst["tier1_ruling"] = ruling
        inst["appeal_deadline"] = M.InstallPact._now_utc().isoformat()
    c.installments[f"{ag}:{i}"] = json.dumps(inst, sort_keys=True)


def settle(c, ag, who=STRANGER):
    return json.loads(as_(who, c, "settle_agreement", ag))


# (rulings per installment, stake, penalty bps, expected to_payee in share terms)
TABLE = [
    (["PAID_ON_TIME"] * 3, 3000, 1000, 0),
    (["PAID_ON_TIME", "PAID_ON_TIME", "PAID_IN_CURE"], 3000, 1000, 100),
    (["PAID_IN_CURE"] * 3, 3000, 1000, 300),
    (["PAID_IN_CURE"] * 3, 3000, 0, 0),
    (["PAID_IN_CURE"] * 3, 3000, 5000, 1500),
    (["PAID_ON_TIME", "PAID_ON_TIME", "NOT_PROVEN"], 3000, 1000, 1000),
    (["PAID_ON_TIME", "NOT_PROVEN", "NOT_PROVEN"], 3000, 1000, 2000),
    (["NOT_PROVEN"] * 3, 3000, 1000, 3000),
    (["PAID_ON_TIME", "PAID_IN_CURE", "NOT_PROVEN"], 3000, 1000, 1100),
    (["PAID_ON_TIME", "PAID_ON_TIME", "VOID"], 3000, 1000, 0),
    (["NOT_PROVEN", "VOID", "PAID_ON_TIME"], 3000, 1000, 1000),
    (["VOID"] * 3, 3000, 1000, 0),
    (["NOT_PROVEN"] * 3, 1000, 1000, 999),
    (["PAID_ON_TIME", "NOT_PROVEN", "NOT_PROVEN"], 1000, 1000, 666),
    (["PAID_IN_CURE", "PAID_ON_TIME", "PAID_ON_TIME"], 1000, 1000, 33),
    (["NOT_PROVEN", "NOT_PROVEN"], 1001, 1000, 1000),
]


class TestGraduatedSettlement(unittest.TestCase):
    pass


def _case(rulings, stake, penalty, to_payee):
    def test(self):
        c = make_contract()
        ag = active(c, installment_count=len(rulings), stake=stake, cure_penalty_bps=penalty)
        for i, r in enumerate(rulings):
            force(c, ag, i, r)
        set_now(LAST_DEADLINE(len(rulings)) + 1)
        out = settle(c, ag)["settlement"]
        self.assertEqual(int(out["to_payee"]) - stake + int(ag_of(c, ag)["bond_slashed"]), to_payee)
        self.assertEqual(int(out["to_payer"]) + int(out["to_payee"]), 2 * stake)
        for who, owed in ((PAYER, int(out["to_payer"])), (PAYEE, int(out["to_payee"]))):
            if owed:
                self.assertEqual(withdraw(c, who), owed)
            else:
                self.assertEqual(c.get_pending_withdrawal(who), "0")
        self.assertTrue(balanced(c)["balanced"])
        self.assertEqual(balanced(c)["balance"], "0")
    return test


for _i, _row in enumerate(TABLE):
    setattr(TestGraduatedSettlement, f"test_table_{_i}", _case(*_row))


class TestSettlementOutcomes(unittest.TestCase):
    def run_outcome(self, rulings):
        c = make_contract()
        ag = active(c, installment_count=len(rulings))
        for i, r in enumerate(rulings):
            force(c, ag, i, r)
        set_now(LAST_DEADLINE(len(rulings)) + 1)
        return settle(c, ag)["settlement"]

    def test_fulfilled(self):
        self.assertEqual(self.run_outcome(["PAID_ON_TIME"] * 3)["outcome"], "FULFILLED")

    def test_cured_only(self):
        self.assertEqual(self.run_outcome(["PAID_ON_TIME", "PAID_IN_CURE", "PAID_IN_CURE"])["outcome"], "CURED")

    def test_graduated(self):
        self.assertEqual(self.run_outcome(["PAID_ON_TIME", "NOT_PROVEN", "NOT_PROVEN"])["outcome"], "GRADUATED")

    def test_defaulted(self):
        self.assertEqual(self.run_outcome(["NOT_PROVEN"] * 3)["outcome"], "DEFAULTED")

    def test_void_makes_it_graduated(self):
        self.assertEqual(self.run_outcome(["PAID_ON_TIME", "PAID_ON_TIME", "VOID"])["outcome"], "GRADUATED")

    def test_counts_are_reported(self):
        out = self.run_outcome(["PAID_ON_TIME", "PAID_IN_CURE", "NOT_PROVEN"])
        self.assertEqual((out["paid_on_time"], out["paid_in_cure"], out["unproven"], out["void"]), (1, 1, 1, 0))


class TestSettleTiming(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)

    def test_early_completion_when_everything_is_proven(self):
        for i in range(3):
            prove(self.c, self.ag, i, i, due(i) - 100)
        finalize_all(self.c, self.ag)
        self.assertLess(set_now(0) or 0, 1)
        set_now(due(2))
        out = settle(self.c, self.ag)
        self.assertEqual(out["settlement"]["outcome"], "FULFILLED")
        self.assertEqual(out["status"], "settled")

    def test_cannot_settle_while_appeal_window_is_open(self):
        for i in range(3):
            prove(self.c, self.ag, i, i, due(i) - 100)
        with self.assertRaises(Exception):
            settle(self.c, self.ag)

    def test_cannot_settle_before_the_proof_deadlines_pass(self):
        set_now(due(1))
        with self.assertRaises(Exception):
            settle(self.c, self.ag)

    def test_nothing_paid_settles_after_the_last_proof_deadline(self):
        set_now(LAST_DEADLINE(3) + 1)
        out = settle(self.c, self.ag)
        self.assertEqual(out["settlement"]["outcome"], "DEFAULTED")
        self.assertEqual([inst_of(self.c, self.ag, i)["final_ruling"] for i in range(3)], ["NOT_PROVEN"] * 3)

    def test_exactly_at_the_last_deadline_is_still_open(self):
        set_now(LAST_DEADLINE(3))
        with self.assertRaises(Exception):
            settle(self.c, self.ag)

    def test_anyone_can_settle(self):
        set_now(LAST_DEADLINE(3) + 1)
        settle(self.c, self.ag, who=PAYER)

    def test_cannot_settle_twice(self):
        set_now(LAST_DEADLINE(3) + 1)
        settle(self.c, self.ag)
        with self.assertRaises(Exception):
            settle(self.c, self.ag)

    def test_cannot_settle_an_unaccepted_agreement(self):
        ag = active(self.c)
        c2 = make_contract()
        from _bootstrap import create
        pending = create(c2)
        set_now(LAST_DEADLINE(3) + 1)
        with self.assertRaises(Exception):
            settle(c2, pending)

    def test_submitted_installment_blocks_settlement_until_resolved(self):
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url_for(1)])
        set_now(LAST_DEADLINE(3) + 1)
        with self.assertRaises(Exception):
            settle(self.c, self.ag)

    def test_expired_proof_unblocks_settlement_as_unproven(self):
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url_for(1)])
        set_now(LAST_DEADLINE(3) + 3 * WINDOW + 5)
        as_(STRANGER, self.c, "expire_unverified", self.ag, 0)
        out = settle(self.c, self.ag)
        self.assertEqual(out["settlement"]["void"], 0)
        self.assertEqual(out["settlement"]["unproven"], 3)

    def test_finalize_installment_needs_the_window_to_close(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "finalize_installment", self.ag, 0)
        finalize_all(self.c, self.ag)
        self.assertEqual(inst_of(self.c, self.ag, 0)["status"], "final")
        self.assertEqual(inst_of(self.c, self.ag, 0)["final_ruling"], "PAID_ON_TIME")

    def test_finalize_requires_a_ruled_installment(self):
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "finalize_installment", self.ag, 0)

    def test_settle_finalizes_a_ruled_installment_lazily(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        set_now(LAST_DEADLINE(3) + 1)
        settle(self.c, self.ag)
        self.assertEqual(inst_of(self.c, self.ag, 0)["status"], "final")

    def test_settlement_is_logged_and_counted(self):
        set_now(LAST_DEADLINE(3) + 1)
        settle(self.c, self.ag)
        self.assertEqual(json.loads(self.c.get_activity(0, 1))[0]["k"], "settled")
        self.assertEqual(json.loads(self.c.get_stats())["settled"], 1)


class TestDeclareDefault(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)

    def declare(self, i=0, who=PAYEE, now=None):
        if now is not None:
            set_now(now)
        return json.loads(as_(who, self.c, "declare_default", self.ag, i))

    def test_payee_declares_after_the_proof_deadline_of_an_unpaid_installment(self):
        out = self.declare(0, now=due(0) + GRACE + WINDOW + 1)
        self.assertEqual(out["breach"]["installment"], 0)

    def test_not_before_the_grace_period_ends(self):
        with self.assertRaises(Exception):
            self.declare(0, now=due(0) + GRACE)

    def test_pending_installment_needs_the_proof_deadline_to_pass(self):
        with self.assertRaises(Exception):
            self.declare(0, now=due(0) + GRACE + 1)

    def test_only_the_payee_may_declare(self):
        for who in (PAYER, STRANGER):
            with self.assertRaises(Exception):
                self.declare(0, who=who, now=due(0) + GRACE + WINDOW + 1)

    def test_cannot_declare_on_a_paid_installment(self):
        prove(self.c, self.ag, 0, 1, FIRST_DUE - 60)
        with self.assertRaises(Exception):
            self.declare(0, now=due(0) + GRACE + WINDOW + 1)

    def test_cannot_declare_twice(self):
        self.declare(0, now=due(0) + GRACE + WINDOW + 1)
        with self.assertRaises(Exception):
            self.declare(0)

    def test_declare_on_a_not_proven_ruling(self):
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url_for(1)])
        set_now(due(0) + GRACE + 5)
        with explorer({url_for(1): "nothing here"}):
            as_(STRANGER, self.c, "verify_installment", self.ag, 0)
        self.assertEqual(self.declare(0)["breach"]["installment"], 0)

    def test_declare_on_a_submitted_installment_is_refused(self):
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url_for(1)])
        with self.assertRaises(Exception):
            self.declare(0, now=due(0) + GRACE + WINDOW + 1)

    def test_index_must_exist(self):
        with self.assertRaises(Exception):
            self.declare(5, now=due(0) + GRACE + WINDOW + 1)

    def test_declaration_is_logged(self):
        self.declare(0, now=due(0) + GRACE + WINDOW + 1)
        self.assertEqual(json.loads(self.c.get_activity(0, 1))[0]["k"], "default")


class TestBreachSettlement(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c, installment_count=4)

    def breach_at(self, i):
        set_now(due(i) + GRACE + WINDOW + 1)
        as_(PAYEE, self.c, "declare_default", self.ag, i)

    def test_settlement_after_a_default_waits_for_the_whole_schedule(self):
        prove(self.c, self.ag, 0, 1, due(0) - 100)
        self.breach_at(1)
        set_now(due(1) + GRACE + 2 * WINDOW + 5)
        with self.assertRaises(Exception):
            settle(self.c, self.ag)
        set_now(LAST_DEADLINE(4) + 1)
        out = settle(self.c, self.ag)["settlement"]
        self.assertEqual(out["outcome"], "GRADUATED")
        self.assertEqual((out["paid_on_time"], out["unproven"]), (1, 3))
        self.assertEqual(out["to_payee"], str(STAKE + 3 * (STAKE // 4)))

    def test_a_default_does_not_bring_settlement_forward(self):
        self.breach_at(0)
        with self.assertRaises(Exception):
            settle(self.c, self.ag)

    def test_installments_proven_ahead_of_the_default_still_count(self):
        prove(self.c, self.ag, 1, 5, due(0) + 100)
        self.breach_at(0)
        set_now(LAST_DEADLINE(4) + 1)
        out = settle(self.c, self.ag)["settlement"]
        self.assertEqual((out["paid_on_time"], out["unproven"]), (1, 3))

    def test_a_default_does_not_settle_by_itself(self):
        self.breach_at(0)
        self.assertEqual(ag_of(self.c, self.ag)["status"], "active")

    def test_later_proof_is_accepted_until_its_own_deadline(self):
        self.breach_at(0)
        set_now(due(3) + GRACE + WINDOW)
        as_(PAYER, self.c, "submit_proof", self.ag, 3, [url_for(1)])
        set_now(due(3) + GRACE + WINDOW + 1)
        with self.assertRaises(Exception):
            as_(PAYER, self.c, "submit_proof", self.ag, 3, [url_for(2)])

    def test_later_proof_right_after_a_default_is_accepted(self):
        self.breach_at(0)
        as_(PAYER, self.c, "submit_proof", self.ag, 1, [url_for(1)])

    def test_unverified_proof_after_default_blocks_until_resolved(self):
        self.breach_at(0)
        as_(PAYER, self.c, "submit_proof", self.ag, 1, [url_for(1)])
        set_now(LAST_DEADLINE(4) + 1)
        with self.assertRaises(Exception):
            settle(self.c, self.ag)

    def test_not_proven_after_default_waits_for_the_cure_end(self):
        self.breach_at(0)
        as_(PAYER, self.c, "submit_proof", self.ag, 1, [url_for(1)])
        with explorer({url_for(1): "nothing"}):
            with self.assertRaises(Exception):
                as_(STRANGER, self.c, "verify_installment", self.ag, 1)
            set_now(due(1) + GRACE + 1)
            out = json.loads(as_(STRANGER, self.c, "verify_installment", self.ag, 1))
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")


class TestWrongfulDefault(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url_for(1)])
        set_now(due(0) + GRACE + 5)
        with explorer({url_for(1): "explorer is lagging"}):
            as_(STRANGER, self.c, "verify_installment", self.ag, 0)
        as_(PAYEE, self.c, "declare_default", self.ag, 0)

    def reprove(self):
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url_for(2)])
        with explorer({url_for(2): tx_json(2, FIRST_DUE - 10)}):
            as_(STRANGER, self.c, "verify_installment", self.ag, 0)

    def test_a_paid_ruling_only_contests_the_default_until_final(self):
        self.reprove()
        rec = ag_of(self.c, self.ag)
        self.assertTrue(rec["breach"]["contested"])
        self.assertEqual(rec["reversed_defaults"], [])
        finalize_all(self.c, self.ag)
        rec = ag_of(self.c, self.ag)
        self.assertIsNone(rec["breach"])
        self.assertEqual(rec["reversed_defaults"], [0])
        self.assertEqual(rec["bond_slashed"], "0")

    def test_no_slash_when_the_paid_ruling_is_overturned_before_finality(self):
        self.reprove()
        self.c._finalize_inst(inst_of(self.c, self.ag, 0), "NOT_PROVEN")
        self.assertFalse(ag_of(self.c, self.ag)["breach"]["contested"])
        set_now(LAST_DEADLINE(3) + 1)
        out = settle(self.c, self.ag)["settlement"]
        self.assertEqual(ag_of(self.c, self.ag)["bond_slashed"], "0")
        self.assertEqual(out["unproven"], 3)
        self.assertTrue(balanced(self.c)["balanced"])

    def test_the_slash_goes_to_the_payer_at_settlement(self):
        self.reprove()
        for i in (1, 2):
            force(self.c, self.ag, i, "PAID_ON_TIME")
        finalize_all(self.c, self.ag)
        set_now(due(2))
        out = settle(self.c, self.ag)["settlement"]
        slash = STAKE * 3000 // 10000
        self.assertEqual(out["to_payer"], str(STAKE + slash))
        self.assertEqual(out["to_payee"], str(STAKE - slash))
        self.assertEqual(out["outcome"], "FULFILLED")
        self.assertTrue(balanced(self.c)["balanced"])

    def test_the_reversal_is_logged(self):
        self.reprove()
        finalize_all(self.c, self.ag)
        kinds = [e["k"] for e in json.loads(self.c.get_activity(0, 10))]
        self.assertIn("reversed", kinds)

    def test_slash_is_capped_at_the_whole_stake(self):
        c = make_contract()
        ag = active(c, installment_count=4)
        for i in range(4):
            rec = ag_of(c, ag)
            rec["breach"] = {"installment": i, "declared_at": rec["created_at"]}
            c._save(ag, rec)
            c._reverse_breach(ag_of(c, ag), i)
            force(c, ag, i, "PAID_ON_TIME")
        set_now(LAST_DEADLINE(4) + 1)
        out = settle(c, ag)["settlement"]
        self.assertEqual(ag_of(c, ag)["bond_slashed"], str(STAKE))
        self.assertEqual(out["to_payee"], "0")
        self.assertEqual(out["to_payer"], str(2 * STAKE))
        self.assertTrue(balanced(c)["balanced"])

    def test_a_default_stays_when_the_installment_is_never_proven(self):
        set_now(LAST_DEADLINE(3) + 1)
        out = settle(self.c, self.ag)["settlement"]
        self.assertEqual(out["unproven"], 3)
        self.assertEqual(ag_of(self.c, self.ag)["bond_slashed"], "0")

    def test_reversal_only_concerns_the_declared_installment(self):
        as_(PAYER, self.c, "submit_proof", self.ag, 1, [url_for(3)])
        with explorer({url_for(3): tx_json(3, FIRST_DUE + 2)}):
            out = json.loads(as_(STRANGER, self.c, "verify_installment", self.ag, 1))
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")
        self.assertIsNotNone(ag_of(self.c, self.ag)["breach"])
        self.assertFalse(ag_of(self.c, self.ag)["breach"].get("contested"))


class TestAccountingThroughSettlement(unittest.TestCase):
    def test_balanced_at_every_step_of_a_full_run(self):
        c = make_contract()
        ag = active(c)
        self.assertTrue(balanced(c)["balanced"])
        for i in range(3):
            prove(c, ag, i, i, due(i) - 100)
            self.assertTrue(balanced(c)["balanced"])
        finalize_all(c, ag)
        set_now(due(2))
        settle(c, ag)
        self.assertTrue(balanced(c)["balanced"])
        withdraw(c, PAYER)
        withdraw(c, PAYEE)
        self.assertEqual(balanced(c)["balance"], "0")
        self.assertTrue(balanced(c)["balanced"])

    def test_two_agreements_do_not_mix(self):
        c = make_contract()
        a = active(c)
        b = active(c, stake=500)
        self.assertEqual(balanced(c)["escrow"], str(2 * STAKE + 2 * 500))
        set_now(LAST_DEADLINE(3) + 1)
        settle(c, a)
        self.assertEqual(balanced(c)["escrow"], str(1000))
        self.assertTrue(balanced(c)["balanced"])


if __name__ == "__main__":
    unittest.main()
