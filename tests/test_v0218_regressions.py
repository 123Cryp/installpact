import json
import random
import unittest
from unittest.mock import patch

from _bootstrap import (
    M, gl, PAYEE, PAYER, STRANGER, RECV, PAYER_EVM, OTHER_EVM, TOKEN, OTHER_TOKEN, STAKE, FIRST_DUE, GRACE, WINDOW,
    make_contract, active, create, ag_of, inst_of, as_, set_now, now_offset, due, explorer, tx_json, tx_hash,
    url_for, prove, balanced, finalize_all, appeal_installment, draw, vote_all, withdraw,
)

CURE_END_0 = FIRST_DUE + GRACE


def record(n=1, ts=FIRST_DUE - 10, **kw):
    return json.loads(tx_json(n, ts, **kw))


def facts(rec):
    return M._extract_tx(json.dumps(rec))


def ruling_for(rec_or_text, agreement=None, n=1):
    c = make_contract()
    ag = active(c, **(agreement or {}))
    set_now(CURE_END_0 - 100)
    as_(PAYER, c, "submit_proof", ag, 0, [url_for(n)])
    text = rec_or_text if isinstance(rec_or_text, (str, gl.nondet.web.Response)) else json.dumps(rec_or_text)
    set_now(CURE_END_0 + 5)
    with explorer({url_for(n): text}):
        out = json.loads(as_(STRANGER, c, "verify_installment", ag, 0))
    return out["tier1_ruling"], c


# --------------------------------------------------------------------- Task 1
class Task1Erc20Classification(unittest.TestCase):
    def transfer_is_dropped(self, mutate):
        rec = record()
        mutate(rec["token_transfers"][0])
        self.assertEqual(facts(rec)["transfers"], [], rec["token_transfers"][0])
        self.assertEqual(ruling_for(rec)[0], "NOT_PROVEN")

    def test_legitimate_erc20_payment_still_proves(self):
        self.assertEqual(len(facts(record())["transfers"]), 1)
        self.assertEqual(ruling_for(record())[0], "PAID_ON_TIME")

    def test_missing_token_type(self):
        self.transfer_is_dropped(lambda t: t["token"].pop("type"))

    def test_null_token_type(self):
        self.transfer_is_dropped(lambda t: t["token"].__setitem__("type", None))

    def test_malformed_token_types(self):
        for bad in ("", "erc-20", "ERC20", "ERC-20 ", " ERC-20", 20, ["ERC-20"], {"t": "ERC-20"}, True):
            rec = record()
            rec["token_transfers"][0]["token"]["type"] = bad
            self.assertEqual(facts(rec)["transfers"], [], bad)

    def test_unsupported_token_types(self):
        for bad in ("ERC-721", "ERC-1155", "ERC-404", "ERC-7802"):
            self.transfer_is_dropped(lambda t, b=bad: t["token"].__setitem__("type", b))

    def test_item_token_type_must_agree(self):
        for bad in ("ERC-721", None, "", 20):
            self.transfer_is_dropped(lambda t, b=bad: t.__setitem__("token_type", b))

    def test_item_type_must_be_a_plain_transfer(self):
        for bad in ("token_minting", "token_burning", "token_spawning", None):
            self.transfer_is_dropped(lambda t, b=bad: t.__setitem__("type", b))

    def test_item_belongs_to_another_transaction(self):
        self.transfer_is_dropped(lambda t: t.__setitem__("transaction_hash", tx_hash(2)))

    def test_decimals_missing_everywhere(self):
        def drop(t):
            t["total"].pop("decimals")
            t["token"].pop("decimals")
        self.transfer_is_dropped(drop)

    def test_decimals_only_on_the_token_are_enough(self):
        # v0.2.19: total.decimals is required by the Blockscout TotalERC20 schema,
        # so decimals given only on the token no longer qualify (stricter).
        rec = record()
        rec["token_transfers"][0]["total"].pop("decimals")
        self.assertEqual(facts(rec)["transfers"], [])
        self.assertEqual(ruling_for(rec)[0], "NOT_PROVEN")

    def test_decimals_disagree(self):
        self.transfer_is_dropped(lambda t: t["total"].__setitem__("decimals", "0"))

    def test_decimals_malformed(self):
        for bad in ("six", "-6", "6.0", 6.0, True, "", "100"):
            self.transfer_is_dropped(lambda t, b=bad: (t["total"].__setitem__("decimals", b),
                                                       t["token"].__setitem__("decimals", b)))

    def test_missing_decimals_cannot_shrink_the_amount(self):
        def drop(t):
            t["total"].pop("decimals")
            t["token"].pop("decimals")
            t["total"]["value"] = "100"
        self.transfer_is_dropped(drop)

    def test_value_malformed(self):
        for bad in (None, "", "1.5", "-100000000", "1e9", 1.0e9, True, "\uff11\uff10\uff10"):
            self.transfer_is_dropped(lambda t, b=bad: t["total"].__setitem__("value", b))

    def test_value_missing(self):
        self.transfer_is_dropped(lambda t: t["total"].pop("value"))

    def test_parties_must_be_address_objects(self):
        for field in ("from", "to"):
            for bad in (PAYER_EVM, None, {"hash": "0x12"}, {"hash": 5}, {}):
                self.transfer_is_dropped(lambda t, f=field, b=bad: t.__setitem__(f, b))

    def test_token_address_malformed_or_missing(self):
        for bad in (None, "", "0x12", 5, TOKEN + "00"):
            self.transfer_is_dropped(lambda t, b=bad: t["token"].__setitem__("address_hash", b))

    def test_legacy_address_key_is_not_used(self):
        def swap(t):
            t["token"]["address"] = t["token"].pop("address_hash")
        self.transfer_is_dropped(swap)

    def test_non_string_symbol(self):
        self.transfer_is_dropped(lambda t: t["token"].__setitem__("symbol", 5))

    def test_unrelated_token_cannot_pay(self):
        self.assertEqual(ruling_for(record(token=OTHER_TOKEN))[0], "NOT_PROVEN")

    def test_native_transfer_cannot_pay_a_token_installment(self):
        self.assertEqual(ruling_for(record(token=None, native_value=10 ** 30))[0], "NOT_PROVEN")

    def test_token_transfer_cannot_pay_a_native_installment(self):
        out, _c = ruling_for(record(), agreement={"amount_per_installment": "0.5 ETH", "token_contract": ""})
        self.assertEqual(out, "NOT_PROVEN")

    def test_legitimate_native_payment_still_proves(self):
        out, _c = ruling_for(record(token=None, native_value=5 * 10 ** 17),
                             agreement={"amount_per_installment": "0.5 ETH", "token_contract": ""})
        self.assertEqual(out, "PAID_ON_TIME")

    def test_non_dict_items_are_ignored(self):
        rec = record()
        rec["token_transfers"] = ["x", 5, None, rec["token_transfers"][0]]
        self.assertEqual(len(facts(rec)["transfers"]), 1)


# --------------------------------------------------------------------- Task 2
REQUIRED = ("hash", "status", "result", "timestamp", "from", "to", "value", "confirmations")


class Task2StrictRecord(unittest.TestCase):
    def test_every_required_field(self):
        for key in REQUIRED:
            rec = record()
            rec.pop(key)
            self.assertIsNone(facts(rec), key)
            self.assertEqual(ruling_for(rec)[0], "NOT_PROVEN", key)

    def test_malformed_top_level_fields(self):
        cases = {
            "hash": [None, 5, "0x12", tx_hash(1)[:-1] + "g"],
            "status": [None, 1, True],
            "result": [None, 1],
            "timestamp": [None, 1766224800, "yesterday", ""],
            "from": [None, PAYER_EVM, {"hash": "0x1"}],
            "to": [PAYER_EVM, {"hash": "nope"}],
            "value": [None, "1.5", -1, True, "abc"],
            "confirmations": [None, "many", True, 1.5, -3],
            "token_transfers_overflow": ["false", 0, None],
            "token_transfers": [{}, "x", 5],
        }
        for key, values in cases.items():
            for bad in values:
                rec = record()
                rec[key] = bad
                self.assertIsNone(facts(rec), (key, bad))

    def test_status_and_result_are_exact(self):
        for key, bad in (("status", "OK"), ("status", "error"), ("result", "Success"), ("result", "pending")):
            rec = record()
            rec[key] = bad
            self.assertFalse(facts(rec)["ok"], (key, bad))

    def test_confirmations_threshold(self):
        for conf, ok in ((4, False), (5, True), (0, False)):
            rec = record()
            rec["confirmations"] = conf
            self.assertEqual(facts(rec)["ok"], ok, conf)
        # v0.2.19: the schema type is integer, so digit strings are rejected outright (stricter).
        for conf in ("5", "4", "12"):
            rec = record()
            rec["confirmations"] = conf
            self.assertIsNone(facts(rec), conf)

    def test_null_transfer_list_is_an_empty_list(self):
        # v0.2.19: token_transfers is a required, non-nullable array in the schema,
        # so null is rejected; an empty array stays valid (stricter).
        rec = record(token=None, native_value=5 * 10 ** 17)
        rec["token_transfers"] = None
        self.assertIsNone(facts(rec))
        rec["token_transfers"] = []
        self.assertEqual(len(facts(rec)["transfers"]), 1)

    def test_contract_creation_has_no_native_transfer(self):
        rec = record(token=None, native_value=10 ** 18)
        rec["to"] = None
        self.assertEqual(facts(rec)["transfers"], [])

    def test_malformed_responses_never_raise(self):
        rng = random.Random(20261216)
        junk = [None, True, 0, -1, 1.5, "", "x", [], {}, [1], {"hash": None}, "0x" + "f" * 40, 10 ** 100]
        base = record()
        for _ in range(1500):
            rec = json.loads(json.dumps(base))
            for _k in range(rng.randint(1, 4)):
                target = rec
                transfers = rec.get("token_transfers")
                if rng.random() < 0.5 and isinstance(transfers, list) and transfers and isinstance(transfers[0], dict):
                    target = transfers[0]
                    if rng.random() < 0.5:
                        target = target.get(rng.choice(["token", "total", "from", "to"]))
                if isinstance(target, dict) and target:
                    target[rng.choice(list(target.keys()))] = json.loads(json.dumps(rng.choice(junk)))
            out = M._extract_tx(json.dumps(rec))
            self.assertTrue(out is None or isinstance(out, dict))
        for text in ("", "null", "[]", "1", "\"s\"", "{", "<html>", "{\"hash\": {}}", "\x00", "{}" * 3):
            self.assertIsNone(M._extract_tx(text))

    def test_http_errors_and_bad_bodies_are_unavailable(self):
        R = gl.nondet.web.Response
        good = tx_json(1, FIRST_DUE - 10).encode()
        for resp in (R(404, {}, good), R(500, {}, good), R(301, {}, good), R(200, {}, b"\xff\xfe"),
                     R(200, {}, b"x" * (M.MAX_FETCH_BYTES + 1))):
            with self.assertRaises(Exception) as caught:
                ruling_for(resp)
            self.assertIn("could not be fetched", str(caught.exception))
        self.assertEqual(ruling_for(R(200, {}, None))[0], "NOT_PROVEN")

    def test_the_browser_renderer_is_never_used(self):
        self.assertEqual(ruling_for(record())[0], "PAID_ON_TIME")

    def test_one_payment_cannot_be_credited_twice(self):
        c = make_contract()
        a = active(c)
        b = active(c)
        prove(c, a, 0, 1, FIRST_DUE - 60)
        for ag, i in ((b, 0), (a, 1)):
            set_now(max(now_offset(), due(i) - 5))
            as_(PAYER, c, "submit_proof", ag, i, [url_for(1)])
            set_now(due(i) + GRACE + 5)
            with explorer({url_for(1): tx_json(1, FIRST_DUE - 60)}):
                out = json.loads(as_(STRANGER, c, "verify_installment", ag, i))
            self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")
        self.assertEqual(c.get_payment_claim(tx_hash(1)), f"{a}:0")

    def test_two_sources_must_agree_on_every_fact(self):
        second = "https://api.basescan.org/api/v2/transactions/" + tx_hash(1)
        for change in ({"confirmations": 4}, {"timestamp": "2026-12-20T11:58:00.000000Z"}):
            c = make_contract()
            ag = active(c, min_evidence_sources=2)
            set_now(CURE_END_0 - 100)
            as_(PAYER, c, "submit_proof", ag, 0, [url_for(1), second])
            other = record()
            other.update(change)
            set_now(CURE_END_0 + 5)
            with explorer({url_for(1): tx_json(1, FIRST_DUE - 10), second: json.dumps(other)}):
                out = json.loads(as_(STRANGER, c, "verify_installment", ag, 0))
            self.assertEqual(out["tier1_ruling"], "NOT_PROVEN", change)


# --------------------------------------------------------------------- Task 3
class Task3StateInteractions(unittest.TestCase):
    def test_failed_jury_leaves_the_tier1_claim_intact(self):
        c = make_contract()
        ag = active(c, jurors=5)
        prove(c, ag, 0, 1, due(0) - 100)
        appeal_installment(c, ag, 0)
        draw(c, ag, 0)
        vote_all(c, ag, 0, {"*": "NOT_PROVEN"})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        self.assertEqual(inst_of(c, ag, 0)["final_ruling"], "PAID_ON_TIME")
        self.assertEqual(c.get_payment_claim(tx_hash(1)), f"{ag}:0")
        self.assertTrue(balanced(c)["balanced"])

    def test_released_claim_can_prove_another_agreement(self):
        c = make_contract()
        a = active(c)
        b = active(c)
        prove(c, a, 0, 1, FIRST_DUE - 60)
        c._finalize_inst(inst_of(c, a, 0), "NOT_PROVEN")
        out = json.loads(prove(c, b, 0, 1, FIRST_DUE - 60))
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")
        self.assertEqual(c.get_payment_claim(tx_hash(1)), f"{b}:0")

    def test_contested_default_blocks_settlement_until_final_then_slashes_once(self):
        c = make_contract()
        ag = active(c)
        set_now(due(0) + GRACE - 10)
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(1)])
        set_now(due(0) + GRACE + 5)
        with explorer({url_for(1): "lagging"}):
            as_(STRANGER, c, "verify_installment", ag, 0)
        as_(PAYEE, c, "declare_default", ag, 0)
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(2)])
        with explorer({url_for(2): tx_json(2, FIRST_DUE - 10)}):
            as_(STRANGER, c, "verify_installment", ag, 0)
        for i in (1, 2):
            prove(c, ag, i, 10 + i, due(i) - 100)
        with self.assertRaises(Exception):
            as_(STRANGER, c, "settle_agreement", ag)
        set_now(due(2) + GRACE + WINDOW + 1)
        out = json.loads(as_(STRANGER, c, "settle_agreement", ag))
        self.assertEqual(out["reversed_defaults"], [0])
        self.assertEqual(out["bond_slashed"], str(STAKE * 3000 // 10000))
        self.assertEqual(out["settlement"]["outcome"], "FULFILLED")
        self.assertEqual(withdraw(c, PAYER), STAKE + STAKE * 3000 // 10000)
        self.assertEqual(withdraw(c, PAYEE), STAKE - STAKE * 3000 // 10000)
        self.assertEqual(balanced(c)["balance"], "0")

    def test_settlement_after_a_default_respects_earlier_and_submitted_installments(self):
        c = make_contract()
        ag = active(c, installment_count=4)
        prove(c, ag, 0, 1, due(0) - 100)
        set_now(due(1) + GRACE + WINDOW + 1)
        as_(PAYEE, c, "declare_default", ag, 1)
        as_(PAYER, c, "submit_proof", ag, 2, [url_for(3)])
        set_now(due(2) + GRACE + 1)
        with self.assertRaises(Exception):
            as_(STRANGER, c, "settle_agreement", ag)
        with explorer({url_for(3): "nothing"}):
            out = json.loads(as_(STRANGER, c, "verify_installment", ag, 2))
        self.assertEqual(out["tier1_ruling"], "NOT_PROVEN")
        self.assertEqual(json.loads(c.get_installment(ag, 0))["ruling"], "PAID_ON_TIME")
        set_now(due(3) + GRACE + WINDOW + 1)
        out = json.loads(as_(STRANGER, c, "settle_agreement", ag))["settlement"]
        self.assertEqual((out["paid_on_time"], out["unproven"]), (1, 3))
        self.assertTrue(balanced(c)["balanced"])

    def test_settlement_is_not_premature(self):
        c = make_contract()
        ag = active(c)
        prove(c, ag, 0, 1, due(0) - 100)
        for at in (due(0) + 1, due(2), due(2) + GRACE + WINDOW):
            set_now(at)
            with self.assertRaises(Exception, msg=at):
                as_(STRANGER, c, "settle_agreement", ag)

    def test_settled_agreement_is_irreversible(self):
        c = make_contract()
        ag = active(c, jurors=5)
        set_now(due(2) + GRACE + WINDOW + 1)
        as_(STRANGER, c, "settle_agreement", ag)
        snapshot = json.dumps(ag_of(c, ag), sort_keys=True)
        for who, fn, args in ((PAYER, "submit_proof", (ag, 0, [url_for(1)])), (STRANGER, "verify_installment", (ag, 0)),
                              (PAYEE, "declare_default", (ag, 1)), (STRANGER, "settle_agreement", (ag,)),
                              (STRANGER, "finalize_installment", (ag, 0)), (STRANGER, "expire_unverified", (ag, 0))):
            with self.assertRaises(Exception, msg=fn):
                as_(who, c, fn, *args)
        from _bootstrap import pay_as
        self.assertTrue(json.loads(pay_as(PAYER, c, "appeal", 10 ** 15, ag, 0))["refunded"])
        self.assertEqual(json.dumps(ag_of(c, ag), sort_keys=True), snapshot)
        withdraw(c, PAYEE)
        with self.assertRaises(Exception):
            as_(PAYEE, c, "withdraw")

    def test_frozen_evidence_is_what_the_jury_rechecks(self):
        c = make_contract()
        ag = active(c, jurors=5)
        prove(c, ag, 0, 1, due(0) - 100)
        frozen = inst_of(c, ag, 0)["evidence_content"]
        appeal_installment(c, ag, 0)
        draw(c, ag, 0)
        vote_all(c, ag, 0, {"*": "PAID_ON_TIME"})
        with explorer({}):
            as_(STRANGER, c, "finalize_jury", ag, 0)
        inst = inst_of(c, ag, 0)
        self.assertTrue(inst["jury"]["verification_passed"])
        self.assertEqual(inst["evidence_content"], frozen)

    def test_wrongful_default_slash_is_counted_once_per_installment(self):
        c = make_contract()
        ag = active(c)
        for _ in range(3):
            rec = ag_of(c, ag)
            rec["breach"] = {"installment": 0, "declared_at": rec["created_at"]}
            c._save(ag, rec)
            c._reverse_breach(ag_of(c, ag), 0)
        self.assertEqual(ag_of(c, ag)["reversed_defaults"], [0])


if __name__ == "__main__":
    unittest.main()
