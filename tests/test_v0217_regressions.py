import json
import unittest
from unittest.mock import patch

from _bootstrap import (
    M, gl, PAYEE, PAYER, STRANGER, JURORS, RECV, STAKE, FIRST_DUE, GRACE, WINDOW, INTERVAL, make_contract, active,
    create, ag_of, inst_of, as_, pay_as, set_now, now_offset, due, explorer, tx_json, tx_hash, url_for, prove,
    balanced, finalize_all, appeal_installment, draw, vote_all, register_jurors, accept, iso,
)

CURE_END_0 = FIRST_DUE + GRACE
SECOND = "https://api.basescan.org/api/v2/transactions/"


def mutate(n, ts, **changes):
    record = json.loads(tx_json(n, ts))
    for key, value in changes.items():
        if value is None:
            record.pop(key, None)
        else:
            record[key] = value
    return json.dumps(record)


def verify(c, ag, i, pages, at):
    set_now(at)
    with explorer(pages):
        return json.loads(as_(STRANGER, c, "verify_installment", ag, i))


class Fix1TransactionValidation(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)
        set_now(CURE_END_0 - 100)
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url_for(1)])

    def ruling(self, text):
        return verify(self.c, self.ag, 0, {url_for(1): text}, CURE_END_0 + 5)["tier1_ruling"]

    def test_good_record_is_paid(self):
        self.assertEqual(self.ruling(tx_json(1, FIRST_DUE - 10)), "PAID_ON_TIME")

    def test_too_few_confirmations(self):
        self.assertEqual(self.ruling(mutate(1, FIRST_DUE - 10, confirmations=4)), "NOT_PROVEN")

    def test_truncated_token_transfer_list(self):
        self.assertEqual(self.ruling(mutate(1, FIRST_DUE - 10, token_transfers_overflow=True)), "NOT_PROVEN")

    def test_missing_result_field(self):
        self.assertEqual(self.ruling(mutate(1, FIRST_DUE - 10, result=None)), "NOT_PROVEN")

    def test_missing_timestamp(self):
        self.assertEqual(self.ruling(mutate(1, FIRST_DUE - 10, timestamp=None)), "NOT_PROVEN")

    def test_unparseable_timestamp(self):
        self.assertEqual(self.ruling(mutate(1, FIRST_DUE - 10, timestamp="yesterday")), "NOT_PROVEN")

    def test_non_erc20_transfer_is_ignored(self):
        record = json.loads(tx_json(1, FIRST_DUE - 10))
        record["token_transfers"][0]["token"]["type"] = "ERC-721"
        self.assertEqual(self.ruling(json.dumps(record)), "NOT_PROVEN")

    def test_transfer_without_a_value_is_ignored(self):
        record = json.loads(tx_json(1, FIRST_DUE - 10))
        record["token_transfers"][0]["total"] = {"token_id": "7"}
        self.assertEqual(self.ruling(json.dumps(record)), "NOT_PROVEN")

    def test_record_for_another_hash_than_the_url(self):
        self.assertEqual(self.ruling(tx_json(2, FIRST_DUE - 10)), "NOT_PROVEN")

    def test_future_timestamp_cannot_prove_early(self):
        c = make_contract()
        ag = active(c)
        set_now(FIRST_DUE - 30)
        as_(PAYER, c, "submit_proof", ag, 0, [url_for(1)])
        with explorer({url_for(1): tx_json(1, FIRST_DUE - 10)}):
            with self.assertRaises(Exception):
                as_(STRANGER, c, "verify_installment", ag, 0)
        self.assertEqual(c.get_payment_claim(tx_hash(1)), "")


class Fix1TwoSourceCorroboration(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c, min_evidence_sources=2)
        self.urls = [url_for(1), SECOND + tx_hash(1)]
        set_now(CURE_END_0 - 100)
        as_(PAYER, self.c, "submit_proof", self.ag, 0, self.urls)

    def test_both_sources_agree(self):
        good = tx_json(1, FIRST_DUE - 10)
        out = verify(self.c, self.ag, 0, {self.urls[0]: good, self.urls[1]: good}, CURE_END_0 + 5)
        self.assertEqual(out["tier1_ruling"], "PAID_ON_TIME")

    def test_one_source_missing(self):
        with self.assertRaises(Exception):
            verify(self.c, self.ag, 0, {self.urls[0]: tx_json(1, FIRST_DUE - 10)}, CURE_END_0 + 5)
        self.assertEqual(inst_of(self.c, self.ag, 0)["status"], "submitted")
        pages = {self.urls[0]: tx_json(1, FIRST_DUE - 10), self.urls[1]: "nothing"}
        self.assertEqual(verify(self.c, self.ag, 0, pages, CURE_END_0 + 6)["tier1_ruling"], "NOT_PROVEN")

    def test_sources_disagree_on_the_facts(self):
        pages = {self.urls[0]: tx_json(1, FIRST_DUE - 10), self.urls[1]: tx_json(1, FIRST_DUE - 10, raw="200000000")}
        self.assertEqual(verify(self.c, self.ag, 0, pages, CURE_END_0 + 5)["tier1_ruling"], "NOT_PROVEN")


class Fix2StaleClaimOnAppeal(unittest.TestCase):
    def test_tier2_hash_change_releases_the_old_claim(self):
        c = make_contract()
        ag = active(c, jurors=5)
        prove(c, ag, 0, 1, due(0) - 100)
        stale = tx_hash(77)
        rec = inst_of(c, ag, 0)
        rec["tx_hash"] = stale
        c.installments[f"{ag}:0"] = json.dumps(rec, sort_keys=True)
        c.payment_claims[stale] = f"{ag}:0"
        c.payment_claims[tx_hash(1)] = ""
        appeal_installment(c, ag, 0)
        draw(c, ag, 0)
        vote_all(c, ag, 0, {"*": "PAID_ON_TIME"})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        self.assertTrue(inst_of(c, ag, 0)["jury"]["verification_passed"])
        self.assertEqual(inst_of(c, ag, 0)["tx_hash"], tx_hash(1))
        self.assertEqual(c.get_payment_claim(stale), "")
        self.assertEqual(c.get_payment_claim(tx_hash(1)), f"{ag}:0")

    def test_a_claim_owned_by_another_case_is_never_released(self):
        c = make_contract()
        ag = active(c, jurors=5)
        prove(c, ag, 0, 1, due(0) - 100)
        rec = inst_of(c, ag, 0)
        rec["tx_hash"] = tx_hash(78)
        c.installments[f"{ag}:0"] = json.dumps(rec, sort_keys=True)
        c.payment_claims[tx_hash(78)] = "ag_9:0"
        c.payment_claims[tx_hash(1)] = ""
        appeal_installment(c, ag, 0)
        draw(c, ag, 0)
        vote_all(c, ag, 0, {"*": "PAID_ON_TIME"})
        as_(STRANGER, c, "finalize_jury", ag, 0)
        self.assertEqual(c.get_payment_claim(tx_hash(78)), "ag_9:0")

    def test_a_final_unpaid_ruling_releases_its_claim(self):
        c = make_contract()
        ag = active(c)
        prove(c, ag, 0, 1, due(0) - 100)
        c._finalize_inst(inst_of(c, ag, 0), "NOT_PROVEN")
        self.assertEqual(c.get_payment_claim(tx_hash(1)), "")


class Fix3BreachFinality(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c, installment_count=4)
        set_now(due(0) + GRACE - 10)
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url_for(1)])
        set_now(due(0) + GRACE + 5)
        with explorer({url_for(1): "lagging"}):
            as_(STRANGER, self.c, "verify_installment", self.ag, 0)
        as_(PAYEE, self.c, "declare_default", self.ag, 0)
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url_for(2)])
        with explorer({url_for(2): tx_json(2, FIRST_DUE - 10)}):
            as_(STRANGER, self.c, "verify_installment", self.ag, 0)

    def test_tier1_paid_only_contests(self):
        breach = ag_of(self.c, self.ag)["breach"]
        self.assertTrue(breach["contested"])
        self.assertEqual(ag_of(self.c, self.ag)["reversed_defaults"], [])

    def test_settlement_waits_while_contested(self):
        set_now(now_offset() + 1)
        with self.assertRaises(Exception):
            as_(STRANGER, self.c, "settle_agreement", self.ag)

    def test_final_paid_reverses(self):
        finalize_all(self.c, self.ag)
        rec = ag_of(self.c, self.ag)
        self.assertIsNone(rec["breach"])
        self.assertEqual(rec["reversed_defaults"], [0])

    def test_final_unpaid_restores_the_default(self):
        set_now(now_offset() + 50)
        self.c._finalize_inst(inst_of(self.c, self.ag, 0), "NOT_PROVEN")
        breach = ag_of(self.c, self.ag)["breach"]
        self.assertFalse(breach["contested"])
        self.assertIn("restored_at", breach)
        self.assertEqual(breach["restored_at"], M.InstallPact._now_utc().isoformat())

    def test_restored_default_settles_with_no_slash(self):
        self.c._finalize_inst(inst_of(self.c, self.ag, 0), "NOT_PROVEN")
        set_now(due(3) + GRACE + WINDOW + 1)
        out = json.loads(as_(STRANGER, self.c, "settle_agreement", self.ag))
        self.assertEqual(out["bond_slashed"], "0")
        self.assertEqual(out["settlement"]["unproven"], 4)
        self.assertTrue(balanced(self.c)["balanced"])

    def test_settlement_finalizes_lazily_and_slashes_once(self):
        for i in (1, 2, 3):
            from test_settlement import force
            force(self.c, self.ag, i, "PAID_ON_TIME")
        set_now(due(3) + GRACE + WINDOW + 1)
        out = json.loads(as_(STRANGER, self.c, "settle_agreement", self.ag))
        self.assertEqual(out["bond_slashed"], str(STAKE * 3000 // 10000))
        self.assertEqual(out["settlement"]["outcome"], "FULFILLED")
        self.assertTrue(balanced(self.c)["balanced"])


class Fix4BreachWindowScope(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c, installment_count=4)

    def declare(self, i):
        set_now(due(i) + GRACE + WINDOW + 1)
        as_(PAYEE, self.c, "declare_default", self.ag, i)

    def test_earlier_installments_keep_their_scheduled_deadline(self):
        self.declare(2)
        for i in (0, 1, 2):
            self.assertEqual(json.loads(self.c.get_installment(self.ag, i))["proof_deadline"], iso(due(i) + GRACE + WINDOW))

    def test_later_installments_keep_their_scheduled_deadline(self):
        self.declare(1)
        self.assertEqual(json.loads(self.c.get_installment(self.ag, 3))["proof_deadline"], iso(due(3) + GRACE + WINDOW))

    def test_contested_default_does_not_shorten(self):
        as_(PAYER, self.c, "submit_proof", self.ag, 1, [url_for(5)])
        set_now(due(1) + GRACE + 5)
        with explorer({url_for(5): "nothing"}):
            as_(STRANGER, self.c, "verify_installment", self.ag, 1)
        as_(PAYEE, self.c, "declare_default", self.ag, 1)
        as_(PAYER, self.c, "submit_proof", self.ag, 1, [url_for(6)])
        with explorer({url_for(6): tx_json(6, due(1) - 10)}):
            as_(STRANGER, self.c, "verify_installment", self.ag, 1)
        set_now(now_offset() + WINDOW + 30)
        as_(PAYER, self.c, "submit_proof", self.ag, 2, [url_for(7)])

    def test_view_reports_the_scheduled_deadline(self):
        self.declare(1)
        view = json.loads(self.c.get_installment(self.ag, 3))
        self.assertEqual(view["proof_deadline"], view["scheduled_proof_deadline"])


class Fix5Drand(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c, jurors=5)
        prove(self.c, self.ag, 0, 1, due(0) - 100)
        appeal_installment(self.c, self.ag, 0)

    def assert_refused(self, **kw):
        with self.assertRaises(Exception):
            draw(self.c, self.ag, 0, **kw)
        self.assertEqual(inst_of(self.c, self.ag, 0)["status"], "appeal_filed")

    def test_valid_round_from_two_relays(self):
        self.assertEqual(len(draw(self.c, self.ag, 0)), 5)

    def test_randomness_not_derived_from_the_signature(self):
        self.assert_refused(bad_randomness=True)

    def test_wrong_round(self):
        inst = inst_of(self.c, self.ag, 0)
        self.assert_refused(round_override=inst["appeal"]["draw_round"] + 1)

    def test_wrong_chain(self):
        self.assert_refused(info={"hash": "00" * 32, "period": 30, "genesis_time": 1595431050})

    def test_wrong_period(self):
        self.assert_refused(info={"hash": M.DRAND_CHAIN_HASH, "period": 3, "genesis_time": 1595431050})

    def test_a_single_relay_is_not_enough(self):
        self.assert_refused(relays=("api.drand.sh",))

    def test_malformed_signature(self):
        self.assertEqual(M._drand_beacon_ok({"round": 5, "signature": "ab" * 10, "previous_signature": "ab" * 96,
                                             "randomness": "ab" * 32}, 5), "")

    def test_round_body_never_raises(self):
        with explorer({}):
            self.assertEqual(M._drand_round(5, 1595431050, 30), "")


class Fix6Clock(unittest.TestCase):
    def test_writes_refuse_without_a_transaction_time(self):
        c = make_contract()
        with patch.dict(gl.message_raw, {}, clear=True):
            with self.assertRaises(Exception):
                create(c)

    def test_views_still_work_without_a_transaction_time(self):
        c = make_contract()
        ag = active(c)
        with patch.dict(gl.message_raw, {}, clear=True):
            view = json.loads(c.get_installment(ag, 0))
        self.assertIsNone(view["overdue"])

    def test_no_system_clock_call_remains(self):
        import inspect
        source = inspect.getsource(M)
        self.assertNotIn("datetime.now(", source)
        self.assertNotIn("utcnow(", source)
        self.assertNotIn("time.time(", source)


ACCEPTED = ["100 USDC", "1,000 USDC", "1,000,000.5 USDC", "0.5 ETH", "100", "100USDC", "31337 wei",
            "1.000000000000000001 ETH"]
REJECTED = ["1,00 USDC", "1,0000 USDC", "1,000,00 USDC", ",100 USDC", "01 USDC", "00.5 ETH", "1. USDC", ".5 ETH",
            "1e6 USDC", "1 000 USDC", "100  USDC", "0x10 USDC", "\uff11\uff10\uff10 USDC", "1.0000000000000000001 ETH",
            "0 USDC", "0.0 ETH", "-1 USDC", "100 USDC extra", "USDC", "1,000.5.5 USDC", "1_000 USDC"]


class Fix7Amounts(unittest.TestCase):
    pass


def _amount_case(text, ok):
    def test(self):
        c = make_contract()
        native = text.endswith(("ETH", "wei")) or not any(ch.isalpha() for ch in text)
        out = create(c, amount_per_installment=text, token_contract="" if native else M.re.sub("x", "x", "0x" + "f4" * 20))
        if ok:
            self.assertIsInstance(out, str, out)
        else:
            self.assertIsInstance(out, dict, text)
            self.assertTrue(out["refunded"])
    return test


for _n, _t in enumerate(ACCEPTED):
    setattr(Fix7Amounts, f"test_accepts_{_n}", _amount_case(_t, True))
for _n, _t in enumerate(REJECTED):
    setattr(Fix7Amounts, f"test_rejects_{_n}", _amount_case(_t, False))


class Fix8JuryPool(unittest.TestCase):
    def test_every_eligible_juror_enters_the_pool(self):
        c = make_contract()
        extra = ["0x" + ("%040x" % (0xAB0000 + n)) for n in range(130)]
        set_now(-1000)
        for n, addr in enumerate(extra):
            pay_as(addr, c, "register_juror", 1 + n)
        set_now(0)
        ag = active(c)
        prove(c, ag, 0, 1, due(0) - 100)
        self.assertTrue(appeal_installment(c, ag, 0)["ok"])
        pool = inst_of(c, ag, 0)["appeal"]["eligible_pool"]
        self.assertEqual(len(pool), 130)
        self.assertIn(extra[0].lower(), [a.lower() for a, _w in pool])
        self.assertEqual(len(draw(c, ag, 0)), 5)


class Fix9Urls(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)
        set_now(100)

    def refused(self, url):
        with self.assertRaises(Exception, msg=url):
            as_(PAYER, self.c, "submit_proof", self.ag, 0, [url])

    def test_bad_shapes(self):
        base = url_for(1)
        for url in (base + "?a=1", base + "#x", base.replace("/api/", "/%61pi/"), base.replace("/api/", "\\api/"),
                    base + "/", base.replace("transactions", "addresses"), "https://base-sepolia.blockscout.com/",
                    "https://base-sepolia.blockscout.com:8443/api/v2/transactions/" + tx_hash(1),
                    "https://u@base-sepolia.blockscout.com/api/v2/transactions/" + tx_hash(1),
                    "https://base-sepolia.blockscout.com/api/v2/transactions/0xZZ",
                    "https://base-sepolia.blockscout.com/api/v2/trans actions/" + tx_hash(1),
                    "https://b\u00e4se-sepolia.blockscout.com/api/v2/transactions/" + tx_hash(1)):
            self.refused(url)

    def test_good_shape(self):
        as_(PAYER, self.c, "submit_proof", self.ag, 0, [url_for(1)])

    def test_upper_case_hash_is_accepted_and_bound(self):
        self.assertEqual(M._url_tx_hash(url_for(1).upper().replace("HTTPS", "https")), tx_hash(1))

    def test_hosts(self):
        for host in ("127.0.0.1", "2130706433", "0x7f000001", "10.0.0.1.example.com", "localhost", "a.localhost",
                     "svc.internal", "x.local", "evil.onion", "0x7f.0x0.example.com", "a..com", "-a.com", "a_b.com",
                     "1.2.3.4", "single"):
            self.assertFalse(M._public_hostname(host), host)
        for host in ("base-sepolia.blockscout.com", "api.basescan.org", "eth.blockscout.com"):
            self.assertTrue(M._public_hostname(host), host)

    def test_creation_refuses_private_hosts(self):
        for host in ("127.0.0.1", "svc.internal", "x.local"):
            out = create(make_contract(), allowed_evidence_domains=host)
            self.assertTrue(out["refunded"], host)


class Fix10EvidenceIntegrity(unittest.TestCase):
    def setUp(self):
        self.c = make_contract()
        self.ag = active(self.c)
        out = json.loads(prove(self.c, self.ag, 0, 1, FIRST_DUE - 60))
        self.frozen = out["evidence_content"]
        self.root = out["evidence_content_root"]

    def test_no_unbound_raw_hash_is_stored(self):
        self.assertNotIn("full_content_sha256", self.frozen[0])

    def test_intact(self):
        self.assertTrue(M._frozen_intact(self.frozen, self.root))

    def test_tx_facts_changed_without_content(self):
        bad = json.loads(json.dumps(self.frozen))
        bad[0]["tx"]["ts"] = "2020-01-01T00:00:00+00:00"
        self.assertFalse(M._frozen_intact(bad, self.root))

    def test_content_and_hash_changed_together(self):
        bad = json.loads(json.dumps(self.frozen))
        tx = bad[0]["tx"]
        tx["ts"] = "2020-01-01T00:00:00+00:00"
        bad[0]["content"] = json.dumps(tx, sort_keys=True)
        bad[0]["excerpt_sha256"] = M.hashlib.sha256(bad[0]["content"].encode()).hexdigest()
        self.assertFalse(M._frozen_intact(bad, self.root))

    def test_url_swapped(self):
        bad = json.loads(json.dumps(self.frozen))
        bad[0]["url"] = url_for(2)
        self.assertFalse(M._frozen_intact(bad, self.root))

    def test_leader_frozen_must_match_its_manifest(self):
        cfg = self.c._cfg(ag_of(self.c, self.ag), 1)
        with explorer({url_for(3): tx_json(3, due(1) - 60)}):
            honest = M._tier1_run([url_for(3)], cfg)
            mine = M._tier1_run([url_for(3)], cfg)
        self.assertTrue(M._tier1_agree(honest, mine))
        honest["frozen"][0]["tx"] = None
        self.assertFalse(M._tier1_agree(honest, mine))

    def test_leader_advisory_value_is_constrained(self):
        cfg = self.c._cfg(ag_of(self.c, self.ag), 1)
        with explorer({url_for(3): tx_json(3, due(1) - 60)}):
            honest = M._tier1_run([url_for(3)], cfg)
            mine = M._tier1_run([url_for(3)], cfg)
        honest["advisory"] = "PAID"
        self.assertFalse(M._tier1_agree(honest, mine))


if __name__ == "__main__":
    unittest.main()
