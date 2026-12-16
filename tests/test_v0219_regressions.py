"""v0.2.19: Blockscout v2 schema-strict parsing of transaction records.

Schema source: blockscout/blockscout-api-v2-swagger, swagger.yaml (commit
bfc604de, Nov 2025). Transaction requires confirmations (integer),
token_transfers (array) and token_transfers_overflow (boolean); value is a
string. TokenTransfer requires block_hash, from, log_index (integer), to,
token, total, transaction_hash, type and token_type. TotalERC20 requires
decimals and value (strings). TokenInfo.decimals is a string.
"""
import json
import unittest

from _bootstrap import (
    M, PAYER, STRANGER, FIRST_DUE, GRACE, make_contract, active, as_, set_now, explorer, tx_json, url_for,
)

CURE_END_0 = FIRST_DUE + GRACE
PAID = ("PAID_ON_TIME", "PAID_IN_CURE")


def record(ts=FIRST_DUE - 10, **kw):
    return json.loads(tx_json(1, ts, **kw))


def native(value=5 * 10 ** 17):
    return record(token=None, native_value=value)


def facts(rec):
    return M._extract_tx(json.dumps(rec))


def ruling(rec, native_agreement=False):
    c = make_contract()
    over = {"amount_per_installment": "0.5 ETH", "token_contract": ""} if native_agreement else {}
    ag = active(c, **over)
    set_now(CURE_END_0 - 100)
    as_(PAYER, c, "submit_proof", ag, 0, [url_for(1)])
    set_now(CURE_END_0 + 5)
    with explorer({url_for(1): json.dumps(rec)}):
        return json.loads(as_(STRANGER, c, "verify_installment", ag, 0))["tier1_ruling"]


class ValidResponsesStillWork(unittest.TestCase):
    def test_erc20_on_time(self):
        self.assertEqual(ruling(record()), "PAID_ON_TIME")

    def test_erc20_in_cure(self):
        self.assertEqual(ruling(record(ts=FIRST_DUE + 10)), "PAID_IN_CURE")

    def test_native_with_valid_empty_transfer_array(self):
        rec = native()
        self.assertEqual(rec["token_transfers"], [])
        self.assertEqual(ruling(rec, native_agreement=True), "PAID_ON_TIME")

    def test_zero_native_value_is_valid_on_a_token_payment(self):
        rec = record()
        self.assertEqual(rec["value"], "0")
        self.assertIsNotNone(facts(rec))
        self.assertEqual(ruling(rec), "PAID_ON_TIME")

    def test_zero_confirmations_is_a_valid_record_but_not_final(self):
        rec = record()
        rec["confirmations"] = 0
        self.assertFalse(facts(rec)["ok"])
        self.assertEqual(ruling(rec), "NOT_PROVEN")

    def test_overflow_true_is_a_valid_record_but_not_accepted(self):
        rec = record()
        rec["token_transfers_overflow"] = True
        self.assertFalse(facts(rec)["ok"])
        self.assertEqual(ruling(rec), "NOT_PROVEN")

    def test_zero_token_amount_is_a_valid_transfer_that_pays_nothing(self):
        rec = record(raw="0")
        self.assertEqual(facts(rec)["transfers"][0]["raw"], "0")
        self.assertEqual(ruling(rec), "NOT_PROVEN")

    def test_log_index_zero_is_valid(self):
        rec = record()
        rec["token_transfers"][0]["log_index"] = 0
        self.assertEqual(ruling(rec), "PAID_ON_TIME")


class TopLevelSchema(unittest.TestCase):
    def assert_rejected(self, rec, native_agreement=False):
        self.assertIsNone(facts(rec))
        self.assertNotIn(ruling(rec, native_agreement), PAID)

    def test_confirmations_missing(self):
        rec = record()
        rec.pop("confirmations")
        self.assert_rejected(rec)

    def test_confirmations_wrong_types(self):
        for bad in ("12", "5", True, False, 12.0, -1, None, [12], {"n": 12}):
            rec = record()
            rec["confirmations"] = bad
            self.assertIsNone(facts(rec), bad)
        rec = record()
        rec["confirmations"] = "12"
        self.assert_rejected(rec)

    def test_overflow_missing(self):
        rec = record()
        rec.pop("token_transfers_overflow")
        self.assert_rejected(rec)

    def test_overflow_wrong_types(self):
        for bad in ("false", "False", 0, 1, None, []):
            rec = record()
            rec["token_transfers_overflow"] = bad
            self.assertIsNone(facts(rec), bad)

    def test_token_transfers_missing(self):
        rec = native()
        rec.pop("token_transfers")
        self.assert_rejected(rec, native_agreement=True)
        rec = record()
        rec.pop("token_transfers")
        self.assert_rejected(rec)

    def test_token_transfers_null(self):
        rec = native()
        rec["token_transfers"] = None
        self.assert_rejected(rec, native_agreement=True)

    def test_token_transfers_wrong_types(self):
        for bad in ({}, "[]", 0, True):
            rec = native()
            rec["token_transfers"] = bad
            self.assertIsNone(facts(rec), bad)

    def test_value_is_a_string_in_the_schema(self):
        for bad in (0, 5 * 10 ** 17, None, True, "0.5", "-1", "", "5e17"):
            rec = native()
            rec["value"] = bad
            self.assertIsNone(facts(rec), bad)
        rec = native()
        rec["value"] = 5 * 10 ** 17
        self.assert_rejected(rec, native_agreement=True)


class TokenTransferSchema(unittest.TestCase):
    REQUIRED = ("block_hash", "from", "log_index", "to", "token", "total", "transaction_hash", "type", "token_type")

    def assert_dropped(self, rec):
        out = facts(rec)
        self.assertIsNotNone(out)
        self.assertEqual(out["transfers"], [])
        self.assertNotIn(ruling(rec), PAID)

    def test_every_required_field(self):
        for key in self.REQUIRED:
            rec = record()
            rec["token_transfers"][0].pop(key)
            self.assert_dropped(rec)

    def test_log_index_wrong_types(self):
        for bad in ("1", True, -1, 1.0, None, [1]):
            rec = record()
            rec["token_transfers"][0]["log_index"] = bad
            self.assertEqual(facts(rec)["transfers"], [], bad)

    def test_block_hash_malformed(self):
        for bad in (None, "", "0x12", 5, "0x" + "g" * 64):
            rec = record()
            rec["token_transfers"][0]["block_hash"] = bad
            self.assertEqual(facts(rec)["transfers"], [], bad)

    def test_transaction_hash_wrong_type(self):
        for bad in (None, 5, ["x"]):
            rec = record()
            rec["token_transfers"][0]["transaction_hash"] = bad
            self.assertEqual(facts(rec)["transfers"], [], bad)

    def test_total_value_must_be_a_string(self):
        for bad in (100000000, 1.0e8, None, True):
            rec = record()
            rec["token_transfers"][0]["total"]["value"] = bad
            self.assert_dropped(rec)

    def test_total_decimals_must_be_a_string(self):
        for bad in (6, None, 6.0, True):
            rec = record()
            rec["token_transfers"][0]["total"]["decimals"] = bad
            self.assertEqual(facts(rec)["transfers"], [], bad)

    def test_token_decimals_required_and_typed(self):
        rec = record()
        rec["token_transfers"][0]["token"].pop("decimals")
        self.assert_dropped(rec)
        for bad in (None, 6, "06x"):
            rec = record()
            rec["token_transfers"][0]["token"]["decimals"] = bad
            self.assertEqual(facts(rec)["transfers"], [], bad)

    def test_duplicate_log_index_makes_the_record_ambiguous(self):
        rec = record()
        rec["token_transfers"].append(json.loads(json.dumps(rec["token_transfers"][0])))
        self.assertIsNone(facts(rec))
        self.assertNotIn(ruling(rec), PAID)

    def test_distinct_log_indexes_are_fine(self):
        rec = record()
        second = json.loads(json.dumps(rec["token_transfers"][0]))
        second["log_index"] = 2
        second["to"] = {"hash": "0x" + "9" * 40}
        rec["token_transfers"].append(second)
        self.assertEqual(len(facts(rec)["transfers"]), 2)
        self.assertEqual(ruling(rec), "PAID_ON_TIME")


if __name__ == "__main__":
    unittest.main()
