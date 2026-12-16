import json
import unittest

from _bootstrap import (
    M, T0, RECV, PAYER_EVM, OTHER_EVM, TOKEN, OTHER_TOKEN, iso, tx_json, tx_hash, BASE,
)


def cfg(**over):
    base = {"recv": RECV, "payer": PAYER_EVM, "amount": "100 USDC", "token": TOKEN, "structured": True,
            "start": iso(0), "excl": False, "due": iso(7200), "cure_end": iso(7800), "terms": "t"}
    base.update(over)
    return base


def page_of(n, ts, **kw):
    text = tx_json(n, ts, **kw)
    tx = M._extract_tx(text)
    return {"url": BASE + tx_hash(n), "tx": tx, "content": json.dumps(tx, sort_keys=True)}


class TestRegistrableDomain(unittest.TestCase):
    pass


REGISTRABLE = [
    ("etherscan.io", "etherscan.io"),
    ("sepolia.etherscan.io", "etherscan.io"),
    ("a.b.c.etherscan.io", "etherscan.io"),
    ("base-sepolia.blockscout.com", "blockscout.com"),
    ("eth.blockscout.com", "blockscout.com"),
    ("blockscout.com", "blockscout.com"),
    ("raw.githubusercontent.com", "githubusercontent.com"),
    ("explorer.example.co.uk", "example.co.uk"),
    ("example.co.uk", "example.co.uk"),
    ("x.y.com.au", "y.com.au"),
    ("scan.example.org.uk", "example.org.uk"),
    ("EXAMPLE.COM.", "example.com"),
    ("localhost", "localhost"),
    ("127.0.0.1", "127.0.0.1"),
    ("10.0.0.5", "10.0.0.5"),
    ("", ""),
    ("co.uk", "co.uk"),
    ("sub.example.io", "example.io"),
]


def _make_registrable(host, expected):
    def test(self):
        self.assertEqual(M._registrable_domain(host), expected)
    return test


for _i, (_h, _e) in enumerate(REGISTRABLE):
    setattr(TestRegistrableDomain, f"test_registrable_{_i}_{_h.replace('.', '_') or 'empty'}", _make_registrable(_h, _e))


class TestParseAmount(unittest.TestCase):
    pass


AMOUNTS = [
    ("250.5 USDT", (2505, 1, "usdt", 0)),
    ("100 USDC", (100, 0, "usdc", 0)),
    ("0.5 ETH", (5, 1, "eth", 0)),
    ("31337 wei", (31337, 0, "wei", 18)),
    ("5 gwei", (5, 0, "gwei", 9)),
    ("1,000 USDC", (1000, 0, "usdc", 0)),
    ("42", (42, 0, "", 0)),
    ("7 tokens", (7, 0, "", 0)),
    ("0.000001 ETH", (1, 6, "eth", 0)),
    ("12.50", (1250, 2, "", 0)),
    ("3 gen", (3, 0, "gen", 0)),
]
for _i, (_t, _e) in enumerate(AMOUNTS):
    setattr(TestParseAmount, f"test_amount_{_i}", (lambda t, e: lambda self: self.assertEqual(M._parse_amount(t), e))(_t, _e))


class TestParseAmountEdges(unittest.TestCase):
    def test_no_number_is_none(self):
        self.assertIsNone(M._parse_amount("USDC"))

    def test_empty_is_none(self):
        self.assertIsNone(M._parse_amount(""))


class TestTransferAmount(unittest.TestCase):
    def tr(self, raw, decimals=6, symbol="usdc"):
        return {"raw": str(raw), "decimals": decimals, "symbol": symbol}

    def test_exact_amount_counts(self):
        self.assertTrue(M._transfer_amount_ok(self.tr(100_000_000), M._parse_amount("100 USDC")))

    def test_larger_amount_counts(self):
        self.assertTrue(M._transfer_amount_ok(self.tr(250_000_000), M._parse_amount("100 USDC")))

    def test_one_unit_short_does_not_count(self):
        self.assertFalse(M._transfer_amount_ok(self.tr(99_999_999), M._parse_amount("100 USDC")))

    def test_fractional_amount_exact(self):
        self.assertTrue(M._transfer_amount_ok(self.tr(250_500_000), M._parse_amount("250.5 USDC")))
        self.assertFalse(M._transfer_amount_ok(self.tr(250_499_999), M._parse_amount("250.5 USDC")))

    def test_wrong_symbol_rejected(self):
        self.assertFalse(M._transfer_amount_ok(self.tr(100_000_000, symbol="dai"), M._parse_amount("100 USDC")))

    def test_native_coin_with_symbol(self):
        native = {"raw": str(5 * 10 ** 17), "decimals": 18, "symbol": ""}
        self.assertTrue(M._transfer_amount_ok(native, M._parse_amount("0.5 ETH")))
        self.assertFalse(M._transfer_amount_ok(native, M._parse_amount("0.6 ETH")))

    def test_native_coin_cannot_pay_a_token_symbol(self):
        native = {"raw": str(10 ** 20), "decimals": 18, "symbol": ""}
        self.assertFalse(M._transfer_amount_ok(native, M._parse_amount("100 USDC")))

    def test_wei_unit_native_only(self):
        native = {"raw": "31337", "decimals": 18, "symbol": ""}
        self.assertTrue(M._transfer_amount_ok(native, M._parse_amount("31337 wei")))
        self.assertFalse(M._transfer_amount_ok({"raw": "31336", "decimals": 18, "symbol": ""}, M._parse_amount("31337 wei")))
        self.assertFalse(M._transfer_amount_ok({"raw": "31337", "decimals": 18, "symbol": "usdc"}, M._parse_amount("31337 wei")))

    def test_gwei_unit(self):
        native = {"raw": str(5 * 10 ** 9), "decimals": 18, "symbol": ""}
        self.assertTrue(M._transfer_amount_ok(native, M._parse_amount("5 gwei")))

    def test_no_symbol_accepts_any_asset(self):
        self.assertTrue(M._transfer_amount_ok(self.tr(100_000_000, symbol="anything"), M._parse_amount("100")))


class TestExtractTx(unittest.TestCase):
    def test_token_transfer_record(self):
        tx = M._extract_tx(tx_json(1, 100))
        self.assertEqual(tx["hash"], tx_hash(1))
        self.assertTrue(tx["ok"])
        self.assertEqual(tx["transfers"][0]["to"], RECV)
        self.assertEqual(tx["transfers"][0]["from"], PAYER_EVM)
        self.assertEqual(tx["transfers"][0]["token"], TOKEN)
        self.assertEqual(tx["transfers"][0]["decimals"], 6)

    def test_native_transfer_record(self):
        tx = M._extract_tx(tx_json(2, 100, token=None, native_value=500))
        self.assertEqual(tx["transfers"][0]["raw"], "500")
        self.assertEqual(tx["transfers"][0]["token"], "")
        self.assertEqual(tx["transfers"][0]["from"], PAYER_EVM)

    def test_failed_status_is_not_ok(self):
        self.assertFalse(M._extract_tx(tx_json(3, 100, status="error"))["ok"])
        self.assertFalse(M._extract_tx(tx_json(3, 100, result="reverted"))["ok"])

    def test_non_json_is_none(self):
        self.assertIsNone(M._extract_tx("<html>to 0xabc</html>"))

    def test_json_without_hash_or_to_is_none(self):
        self.assertIsNone(M._extract_tx(json.dumps({"hash": tx_hash(1)})))
        self.assertIsNone(M._extract_tx(json.dumps({"to": {"hash": RECV}})))

    def test_malformed_hash_is_none(self):
        self.assertIsNone(M._extract_tx(json.dumps({"hash": "0x12", "to": {"hash": RECV}})))

    def test_volatile_confirmations_are_not_kept(self):
        a = M._extract_tx(tx_json(4, 100))
        record = json.loads(tx_json(4, 100))
        record["confirmations"] = 999
        self.assertEqual(a, M._extract_tx(json.dumps(record)))

    def test_epoch_timestamps_are_rejected_not_guessed(self):
        for value in (int(T0.timestamp() * 1000), int(T0.timestamp()), str(int(T0.timestamp()))):
            record = json.loads(tx_json(5, 0))
            record["timestamp"] = value
            self.assertIsNone(M._extract_tx(json.dumps(record)), value)

    def test_non_numeric_amount_is_skipped(self):
        record = json.loads(tx_json(6, 0))
        record["token_transfers"][0]["total"]["value"] = "abc"
        self.assertEqual(M._extract_tx(json.dumps(record))["transfers"], [])

    def test_address_case_is_normalised(self):
        record = json.loads(tx_json(7, 0))
        record["token_transfers"][0]["to"]["hash"] = RECV.upper().replace("0X", "0x")
        self.assertEqual(M._extract_tx(json.dumps(record))["transfers"][0]["to"], RECV)


class TestCandidates(unittest.TestCase):
    def test_on_time_payment(self):
        self.assertEqual(M._installment_candidates([page_of(1, 7000)], cfg()), [[tx_hash(1), "on_time"]])

    def test_payment_exactly_at_due_is_on_time(self):
        self.assertEqual(M._installment_candidates([page_of(1, 7200)], cfg())[0][1], "on_time")

    def test_one_second_after_due_is_cure(self):
        self.assertEqual(M._installment_candidates([page_of(1, 7201)], cfg())[0][1], "cure")

    def test_payment_exactly_at_grace_end_is_cure(self):
        self.assertEqual(M._installment_candidates([page_of(1, 7800)], cfg())[0][1], "cure")

    def test_one_second_after_grace_is_missed(self):
        self.assertEqual(M._installment_candidates([page_of(1, 7801)], cfg()), [])

    def test_before_window_start_is_rejected(self):
        self.assertEqual(M._installment_candidates([page_of(1, -1)], cfg()), [])

    def test_start_is_inclusive_for_the_first_installment(self):
        self.assertEqual(len(M._installment_candidates([page_of(1, 0)], cfg())), 1)

    def test_start_is_exclusive_for_later_installments(self):
        c = cfg(start=iso(7200), due=iso(10800), cure_end=iso(11400), excl=True)
        self.assertEqual(M._installment_candidates([page_of(1, 7200)], c), [])
        self.assertEqual(len(M._installment_candidates([page_of(1, 7201)], c)), 1)

    def test_wrong_payer_rejected(self):
        self.assertEqual(M._installment_candidates([page_of(1, 7000, frm=OTHER_EVM)], cfg()), [])

    def test_wrong_recipient_rejected(self):
        self.assertEqual(M._installment_candidates([page_of(1, 7000, to=OTHER_EVM)], cfg()), [])

    def test_wrong_token_contract_rejected(self):
        self.assertEqual(M._installment_candidates([page_of(1, 7000, token=OTHER_TOKEN)], cfg()), [])

    def test_failed_transaction_rejected(self):
        self.assertEqual(M._installment_candidates([page_of(1, 7000, status="error")], cfg()), [])

    def test_underpayment_rejected_overpayment_accepted(self):
        self.assertEqual(M._installment_candidates([page_of(1, 7000, raw="99999999")], cfg()), [])
        self.assertEqual(len(M._installment_candidates([page_of(1, 7000, raw="900000000")], cfg())), 1)

    def test_on_time_candidate_is_ordered_before_cure(self):
        pages = [page_of(1, 7500), page_of(2, 7000)]
        self.assertEqual([c[1] for c in M._installment_candidates(pages, cfg())], ["on_time", "cure"])

    def test_same_transaction_on_two_pages_is_one_candidate(self):
        self.assertEqual(len(M._installment_candidates([page_of(1, 7000), page_of(1, 7000)], cfg())), 1)

    def test_native_candidate(self):
        c = cfg(amount="500 wei", token="")
        self.assertEqual(len(M._installment_candidates([page_of(1, 7000, token=None, native_value=500)], c)), 1)
        self.assertEqual(M._installment_candidates([page_of(1, 7000, token=None, native_value=499)], c), [])

    def test_token_amount_cannot_be_paid_in_native_coin(self):
        self.assertEqual(M._installment_candidates([page_of(1, 7000, token=None, native_value=10 ** 30)], cfg()), [])

    def test_text_pages_never_become_candidates(self):
        page = {"url": "u", "tx": None, "content": f"paid 100 to {RECV}"}
        self.assertEqual(M._installment_candidates([page], cfg()), [])


class TestTextGate(unittest.TestCase):
    def page(self, text):
        return {"url": "https://x/y", "tx": None, "content": text}

    def test_passes_with_both_addresses_and_amount(self):
        self.assertTrue(M._text_gate([self.page(f"from {PAYER_EVM} to {RECV} value 100 USDC")], cfg()))

    def test_fails_without_payer(self):
        self.assertFalse(M._text_gate([self.page(f"to {RECV} value 100")], cfg()))

    def test_fails_without_receiving_address(self):
        self.assertFalse(M._text_gate([self.page(f"from {PAYER_EVM} value 100")], cfg()))

    def test_fails_when_amount_far_from_address(self):
        far = f"to {RECV} " + "x" * 700 + " 100 from " + PAYER_EVM
        self.assertFalse(M._text_gate([self.page(far)], cfg()))

    def test_amount_is_a_whole_number_match(self):
        self.assertFalse(M._text_gate([self.page(f"from {PAYER_EVM} to {RECV} value 1000")], cfg()))

    def test_transaction_pages_do_not_feed_the_text_gate(self):
        self.assertFalse(M._text_gate([page_of(1, 7000)], cfg()))


class TestFrozenEvidence(unittest.TestCase):
    def frozen(self):
        pages = [{"url": "https://a.example/x", "tx": None, "content": "hello",
                  "excerpt_sha256": M.hashlib.sha256(b"hello").hexdigest(), "full_content_sha256": M.hashlib.sha256(b"hello").hexdigest()}]
        return pages

    def test_root_and_intact(self):
        pages = self.frozen()
        self.assertTrue(M._frozen_intact(pages, M._evidence_root(pages)))

    def test_tampered_content_breaks_integrity(self):
        pages = self.frozen()
        root = M._evidence_root(pages)
        pages[0]["content"] = "tampered"
        self.assertFalse(M._frozen_intact(pages, root))

    def test_wrong_root_breaks_integrity(self):
        self.assertFalse(M._frozen_intact(self.frozen(), "0" * 64))

    def test_empty_evidence_is_never_intact(self):
        self.assertFalse(M._frozen_intact([], M._evidence_root([])))

    def test_frozen_must_match_manifest(self):
        pages = self.frozen()
        result = {"frozen": pages, "evidence_manifest": M._manifest(pages)}
        self.assertTrue(M._frozen_consistent(result))
        result["evidence_manifest"][0][1] = "0" * 64
        self.assertFalse(M._frozen_consistent(result))

    def test_oversized_frozen_content_is_inconsistent(self):
        pages = self.frozen()
        pages[0]["content"] = "x" * 6001
        pages[0]["excerpt_sha256"] = M.hashlib.sha256(pages[0]["content"].encode()).hexdigest()
        self.assertFalse(M._frozen_consistent({"frozen": pages, "evidence_manifest": M._manifest(pages)}))

    def test_excerpt_keeps_the_text_around_the_address(self):
        text = "a" * 1000 + RECV + "b" * 1000
        ex = M._excerpt(text, [RECV])
        self.assertIn(RECV, ex)
        self.assertLessEqual(len(ex), 6000)
        self.assertEqual(len(ex), 800 + len(RECV))

    def test_excerpt_without_anchor_is_the_head(self):
        self.assertEqual(M._excerpt("z" * 5000, [RECV]), "z" * 1500)


class TestAgreement(unittest.TestCase):
    def good(self):
        pages = [page_of(1, 7000)]
        return {"ruling_pre": "PAID_ON_TIME", "candidates": [[tx_hash(1), "on_time"]], "text_bucket": "",
                "structured_present": True, "pages_with_address": [True], "reasoning": "ok",
                "evidence_manifest": M._manifest(M._gather_pages([], [])), "frozen": []}

    def test_tier1_rejects_error_results(self):
        self.assertFalse(M._tier1_agree({"error": "X"}, self.good()))
        self.assertFalse(M._tier1_agree(self.good(), {"error": "X"}))

    def test_tier1_rejects_non_dicts(self):
        self.assertFalse(M._tier1_agree(None, self.good()))

    def test_tier1_exact_fields(self):
        a, b = self.good(), self.good()
        self.assertTrue(M._tier1_agree(a, b))
        for key, value in (("ruling_pre", "NOT_PROVEN"), ("candidates", []), ("text_bucket", "cure"),
                           ("structured_present", False), ("pages_with_address", [False])):
            b = self.good()
            b[key] = value
            self.assertFalse(M._tier1_agree(a, b), key)

    def test_tier1_reasoning_may_differ_but_is_bounded(self):
        a, b = self.good(), self.good()
        b["reasoning"] = "different words"
        self.assertTrue(M._tier1_agree(a, b))
        a["reasoning"] = "x" * 2001
        self.assertFalse(M._tier1_agree(a, b))

    def test_tier2_compares_three_fields(self):
        a = {"ruling_pre": "NOT_PROVEN", "candidates": [], "text_bucket": ""}
        self.assertTrue(M._tier2_agree(a, dict(a)))
        self.assertFalse(M._tier2_agree(a, dict(a, ruling_pre="PAID_ON_TIME")))
        self.assertFalse(M._tier2_agree(a, {"error": "X"}))


if __name__ == "__main__":
    unittest.main()
