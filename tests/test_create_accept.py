import json
import unittest

from _bootstrap import (
    PAYEE, PAYER, STRANGER, RECV, PAYER_EVM, TOKEN, STAKE, FIRST_DUE, INTERVAL, DOMAINS,
    make_contract, create, accept, ag_of, as_, pay_as, set_now, iso, balanced, withdraw, gl, u256,
)


def refused(test, c, **over):
    out = create(c, **over)
    test.assertIsInstance(out, dict, out)
    test.assertTrue(out["refunded"])
    test.assertFalse(out["ok"])
    return out


class TestCreateValid(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()

    def test_creates_agreement_and_escrows_stake(self):
        ag = create(self.c)
        self.assertEqual(ag, "ag_0")
        rec = ag_of(self.c, ag)
        self.assertEqual(rec["status"], "created")
        self.assertEqual(rec["payee"], PAYEE)
        self.assertEqual(rec["stake_amount"], str(STAKE))
        self.assertEqual(rec["installment_count"], 3)
        self.assertEqual(balanced(self.c)["escrow"], str(STAKE))

    def test_schedule_is_anchored_on_chain(self):
        rec = ag_of(self.c, create(self.c))
        self.assertEqual(rec["receiving_address"], RECV)
        self.assertEqual(rec["payer_address"], PAYER_EVM)
        self.assertEqual(rec["token_contract"], TOKEN)
        self.assertEqual(rec["amount"], "100 USDC")
        self.assertEqual(rec["interval_seconds"], INTERVAL)
        self.assertEqual(rec["allowed_evidence_domains"], ["base-sepolia.blockscout.com", "api.basescan.org"])

    def test_addresses_are_stored_lowercase(self):
        rec = ag_of(self.c, create(self.c, receiving_address=RECV.upper().replace("0X", "0x"), payer_address=PAYER_EVM.upper().replace("0X", "0x")))
        self.assertEqual(rec["receiving_address"], RECV)
        self.assertEqual(rec["payer_address"], PAYER_EVM)

    def test_native_coin_schedule(self):
        rec = ag_of(self.c, create(self.c, amount_per_installment="0.5 ETH", token_contract=""))
        self.assertEqual(rec["token_contract"], "")

    def test_wei_and_gwei_native_amounts(self):
        self.assertEqual(create(self.c, amount_per_installment="31337 wei", token_contract=""), "ag_0")
        self.assertEqual(create(self.c, amount_per_installment="5 gwei", token_contract=""), "ag_1")

    def test_symbol_less_amount_with_token(self):
        self.assertEqual(create(self.c, amount_per_installment="100"), "ag_0")

    def test_two_source_agreement_needs_two_registrable_domains(self):
        self.assertEqual(create(self.c, min_evidence_sources=2), "ag_0")

    def test_ids_increment(self):
        self.assertEqual([create(self.c) for _ in range(3)], ["ag_0", "ag_1", "ag_2"])
        self.assertEqual(self.c.total_agreements(), 3)

    def test_domains_are_normalised_and_deduplicated(self):
        rec = ag_of(self.c, create(self.c, allowed_evidence_domains=" Base.BlockScout.com., base.blockscout.com ,api.basescan.org"))
        self.assertEqual(rec["allowed_evidence_domains"], ["base.blockscout.com", "api.basescan.org"])

    def test_creation_is_logged(self):
        create(self.c)
        log = json.loads(self.c.get_activity(0, 10))
        self.assertEqual(log[0]["k"], "created")
        self.assertEqual(log[0]["a"], "ag_0")


INVALID = {
    "zero_stake": dict(stake=0),
    "payer_is_payee": dict(payer=PAYEE),
    "payer_not_address": dict(payer="payer"),
    "empty_terms": dict(terms=""),
    "blank_terms": dict(terms="   "),
    "long_terms": dict(terms="x" * 2001),
    "short_receiving": dict(receiving_address="0x1234"),
    "btc_receiving": dict(receiving_address="bc1qxyz0000000000000000000000000000000000"),
    "empty_receiving": dict(receiving_address=""),
    "bad_payer_address": dict(payer_address="0xnothex" + "0" * 32),
    "payer_address_equals_receiving": dict(payer_address=RECV),
    "empty_amount": dict(amount_per_installment=""),
    "word_amount": dict(amount_per_installment="abc"),
    "zero_amount": dict(amount_per_installment="0 USDC"),
    "negative_amount": dict(amount_per_installment="-5 USDC"),
    "two_numbers_amount": dict(amount_per_installment="1 2 3"),
    "bad_token_contract": dict(token_contract="0x12"),
    "token_symbol_without_contract": dict(token_contract=""),
    "native_with_token_contract": dict(amount_per_installment="1 ETH"),
    "one_installment": dict(installment_count=1),
    "zero_installments": dict(installment_count=0),
    "thirteen_installments": dict(installment_count=13),
    "short_interval": dict(interval_seconds=299),
    "long_interval": dict(interval_seconds=90 * 24 * 3600 + 1),
    "short_grace": dict(grace_seconds=59),
    "grace_longer_than_interval": dict(grace_seconds=INTERVAL + 1),
    "short_window": dict(window_seconds=119),
    "long_window": dict(window_seconds=7 * 24 * 3600 + 1),
    "negative_penalty": dict(cure_penalty_bps=-1),
    "huge_penalty": dict(cure_penalty_bps=5001),
    "first_due_too_soon": dict(first_due_iso=iso(119)),
    "first_due_too_far": dict(first_due_iso=iso(91 * 24 * 3600)),
    "first_due_garbage": dict(first_due_iso="tomorrow"),
    "no_domains": dict(allowed_evidence_domains=""),
    "bad_domain": dict(allowed_evidence_domains="not a domain"),
    "domain_with_path": dict(allowed_evidence_domains="blockscout.com/api"),
    "amount_bad_grouping": dict(amount_per_installment="1,0,0 USDC"),
    "amount_too_many_decimals": dict(amount_per_installment="1.0000000000000000001 USDC"),
    "amount_long_symbol": dict(amount_per_installment="5 ABCDEFGHIJKLMN"),
    "domain_with_credentials": dict(allowed_evidence_domains="a@blockscout.com"),
    "too_many_domains": dict(allowed_evidence_domains=",".join(f"d{i}.com" for i in range(11))),
    "zero_sources": dict(min_evidence_sources=0),
    "three_sources": dict(min_evidence_sources=3),
    "two_sources_one_registrable_domain": dict(min_evidence_sources=2, allowed_evidence_domains="base.blockscout.com,eth.blockscout.com"),
}


class TestCreateInvalid(unittest.TestCase):
    pass


def _case(name, over):
    def test(self):
        c = make_contract()
        stake = over.get("stake", STAKE)
        out = refused(self, c, **over)
        self.assertEqual(c.total_agreements(), 0)
        self.assertEqual(c.get_pending_withdrawal(PAYEE), str(stake))
        self.assertEqual(out["amount"], str(stake))
        self.assertTrue(balanced(c)["balanced"])
        self.assertEqual(balanced(c)["escrow"], "0")
    return test


for _name, _over in INVALID.items():
    setattr(TestCreateInvalid, f"test_refunds_{_name}", _case(_name, _over))


class TestRefundIsWithdrawable(unittest.TestCase):
    def test_refund_can_be_withdrawn_in_full(self):
        c = make_contract()
        refused(self, c, installment_count=1)
        self.assertEqual(withdraw(c, PAYEE), STAKE)
        self.assertEqual(balanced(c)["balance"], "0")
        self.assertTrue(balanced(c)["balanced"])

    def test_refund_reason_is_reported(self):
        c = make_contract()
        out = refused(self, c, installment_count=1)
        self.assertIn("installment_count", out["reason"])


class TestAccept(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = create(self.c)

    def test_payer_accepts_with_exact_stake(self):
        out = accept(self.c, self.ag)
        self.assertTrue(out["ok"])
        rec = ag_of(self.c, self.ag)
        self.assertEqual(rec["status"], "active")
        self.assertIsNotNone(rec["accepted_at"])
        self.assertEqual(balanced(self.c)["escrow"], str(2 * STAKE))

    def test_wrong_caller_is_refunded(self):
        out = accept(self.c, self.ag, caller=STRANGER)
        self.assertTrue(out["refunded"])
        self.assertEqual(self.c.get_pending_withdrawal(STRANGER), str(STAKE))
        self.assertEqual(ag_of(self.c, self.ag)["status"], "created")

    def test_payee_cannot_accept_own_agreement(self):
        self.assertTrue(accept(self.c, self.ag, caller=PAYEE)["refunded"])

    def test_wrong_amount_is_refunded_not_reverted(self):
        for value in (STAKE - 1, STAKE + 1, 0):
            out = accept(self.c, self.ag, stake=value)
            self.assertTrue(out["refunded"], value)
        self.assertEqual(ag_of(self.c, self.ag)["status"], "created")
        self.assertEqual(self.c.get_pending_withdrawal(PAYER), str((STAKE - 1) + (STAKE + 1)))
        self.assertTrue(balanced(self.c)["balanced"])

    def test_cannot_accept_twice(self):
        accept(self.c, self.ag)
        self.assertTrue(accept(self.c, self.ag)["refunded"])
        self.assertEqual(balanced(self.c)["escrow"], str(2 * STAKE))

    def test_cannot_accept_after_first_due(self):
        set_now(FIRST_DUE + 1)
        out = accept(self.c, self.ag)
        self.assertTrue(out["refunded"])
        self.assertIn("first installment", out["reason"])

    def test_can_accept_exactly_at_first_due(self):
        set_now(FIRST_DUE)
        self.assertTrue(accept(self.c, self.ag)["ok"])

    def test_unknown_agreement_is_refunded(self):
        out = accept(self.c, "ag_99")
        self.assertTrue(out["refunded"])
        self.assertEqual(self.c.get_pending_withdrawal(PAYER), str(STAKE))

    def test_cancelled_agreement_cannot_be_accepted(self):
        as_(PAYEE, self.c, "cancel_agreement", self.ag)
        self.assertTrue(accept(self.c, self.ag)["refunded"])


class TestCancelAndExpire(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = create(self.c)

    def test_payee_cancels_and_is_refunded(self):
        as_(PAYEE, self.c, "cancel_agreement", self.ag)
        self.assertEqual(ag_of(self.c, self.ag)["status"], "cancelled")
        self.assertEqual(withdraw(self.c, PAYEE), STAKE)
        self.assertTrue(balanced(self.c)["balanced"])
        self.assertEqual(json.loads(self.c.get_stats())["cancelled"], 1)

    def test_only_payee_can_cancel(self):
        for who in (PAYER, STRANGER):
            with self.assertRaises(Exception):
                as_(who, self.c, "cancel_agreement", self.ag)

    def test_cannot_cancel_after_accept(self):
        accept(self.c, self.ag)
        with self.assertRaises(Exception):
            as_(PAYEE, self.c, "cancel_agreement", self.ag)

    def test_cannot_cancel_twice(self):
        as_(PAYEE, self.c, "cancel_agreement", self.ag)
        with self.assertRaises(Exception):
            as_(PAYEE, self.c, "cancel_agreement", self.ag)

    def test_expire_unaccepted_needs_first_due_to_pass(self):
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "expire_unaccepted", self.ag)
        set_now(FIRST_DUE)
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "expire_unaccepted", self.ag)

    def test_anyone_can_expire_an_unaccepted_agreement_after_first_due(self):
        set_now(FIRST_DUE + 1)
        as_(STRANGER, self.c, "expire_unaccepted", self.ag)
        self.assertEqual(ag_of(self.c, self.ag)["status"], "cancelled")
        self.assertEqual(withdraw(self.c, PAYEE), STAKE)
        self.assertTrue(balanced(self.c)["balanced"])

    def test_cannot_expire_an_accepted_agreement(self):
        accept(self.c, self.ag)
        set_now(FIRST_DUE + 1)
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "expire_unaccepted", self.ag)


if __name__ == "__main__":
    unittest.main()
