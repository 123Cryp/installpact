# Changelog

Project versions. The first line of `contract_deploy.py` (`# v0.2.16`) is the GenVM runner version required by GenLayer Studio, not the project version, and is intentionally unchanged.

## 1.0.3 (contract 0.2.23)

Fix for a third steward review finding. When the payee declared a default later than the proof deadline of that installment plus one window, the shortened deadline of a later installment was already in the past, although its own proof window was still open. Settlement could then count it as unpaid at once.

- A declared default no longer has any effect on another installment. Every installment keeps the proof deadline fixed at creation, an unproven ruling is never issued before the end of its own grace period, and settlement waits until every installment is final or past its own proof deadline.
- Removed: `_breach_active`, `_default_final`, `_default_pending`, `_after_declared`, `_default_final_at`, `_breach_window_end`, `_accelerated`, `_effective_deadline` and the guards that used them. `proof_deadline` and `scheduled_proof_deadline` in the views are now always equal; both keys stay for compatibility.
- An evidence page that cannot be fetched (network failure, any answer other than HTTP 200, oversized or undecodable body) no longer counts as an empty page. Where the outcome would be unproven, `verify_installment` now refuses to rule and the proof stays submitted. Before, anyone could call it during an explorer outage after the grace period; past the proof deadline the payer could not file again, and an appeal judges the evidence frozen at Tier 1, which was empty. Validators must agree that a page was unavailable. A page that stays unreadable is still closed as unproven by `expire_unverified` after three windows.
- A malformed amount (two spaces before the symbol, leading zeros) now gets a matching error message instead of "must be greater than zero".
- Unchanged: contesting, reversing and restoring a default, and the 30% slash for a wrongful one.
- Behavior change: an agreement with a declared default settles at the end of the schedule, not earlier.
- Interface and storage are unchanged (`tools/compat_check.py` against 0.2.21: compatible, 35 public methods, 16 storage fields). `index.html`: Settle is no longer offered early because of a default, and the declare dialog states the effect.
- Tests: new `tests/test_v0222_default_independence.py` and `tests/test_v0223_unavailable_evidence.py`. Three older tests that expected an unproven ruling for an unreachable page were rewritten. 20 tests of the removed acceleration rules were deleted from `test_v0220_regressions.py` and `test_v0221_regressions.py`, and tests in three older files were rewritten to the new rule. 561 tests pass on both contract files.
- Deployed and run by hand on GenLayer Studio at `0x03a28DB9276Ab1cCB13Ca847e1F018eE471FD207` (see TEST_REPORT.md). Appeals, jury rulings and an explorer outage were not exercised there.

## 1.0.2 (contract 0.2.21)

Fix for a second steward review finding on the 1.0.0 submission. A declared, uncontested default shortened the proof window of every later installment to one window after the declaration. If that default was later contested and reversed after the later installment's original proof deadline, the payer had no chance to file the blocked proof, settlement counted the installment as unpaid and gave its stake share to the payee.

- A deadline is now shortened only once the declared default is final. While the default is provisional (the declared installment is still open, ruled and appealable, or contested) every later installment keeps its scheduled proof deadline, so a proof can be filed at any time up to it.
- When the default becomes final, the shortened window of one proof window starts at that moment, not at the declaration: at the end of the appeal window of the unappealed unproven ruling (independent of who calls `finalize_installment` and when), at the moment a contested default is restored (`restored_at`), at the finalization time after an appeal, or at the proof deadline of a declared installment that was never proven.
- An unappealed unproven ruling on the declared installment counts as a final default as soon as its appeal window closes, even before anyone calls `finalize_installment` (nothing can change it then: no reopen, no appeal). So the shortened deadline is visible from that moment and never jumps backwards when the ruling is finalized later.
- `_accelerated` now means a final default shortening later installments. A new helper `_after_declared` is true for the installments after an uncontested declared default, and `_default_pending` is true for them while the default is not final, which keeps every negative outcome for them blocked as in 0.2.20.
- Interface and storage are unchanged (`tools/compat_check.py` against 0.2.20: compatible, 35 public methods, 16 storage fields). `index.html` changes only in the default contract address after the new deployment.
- Tests: 11 new tests in `tests/test_v0221_regressions.py`; against the 0.2.20 contract 8 of them fail (6 failures, 2 errors). Older tests adjusted: `test_a_default_stays_when_the_installment_is_never_proven` (clock moved one second later because the window now starts at finality); the provisional-default test in `test_v0220_regressions.py` now asserts `_default_pending` and not `_accelerated`; and three `test_v0220_regressions.py` tests that waited past the declared installment's appeal window now hold that installment under a pending appeal (`keep_declared_open`), because without it the default is final there and their premise (a default that can still change) no longer holds. 568 tests pass on both contract files.
- Deployed and run by hand on GenLayer Studio at `0x206dA1ef57C466C458f492C245567e70b85D2391` (see TEST_REPORT.md). Appeals and jury rulings were not exercised there.

## 1.0.1 (contract 0.2.20)

Fix for a steward review finding on the 1.0.0 submission. A declared default accelerated every later installment at once, so a later proof that did not qualify could be ruled NOT_PROVEN inside its own cure window while the default was still provisional (its Tier-1 ruling appealable). If the default was then contested and reversed, that later installment stayed final and unpaid, a genuine on-time payment could no longer be proven, and settlement gave its stake share to the payee.

- New helper `_default_pending(ag, index)`: the installment is accelerated and the declared default is not final yet. While it is true, no negative outcome for that installment can be created or finalized: `verify_installment` refuses an unproven ruling (inside or after the cure window), `expire_unverified` refuses to close the proof as unproven, `finalize_installment` refuses a stored unproven ruling, and `settle_agreement` leaves such a ruling unfinalized. The proof stays submitted and can be verified or replaced later. `_finalize_inst` carries the same guard for every caller (manual finalization, jury, stuck-appeal timeout, settlement), so no path can make an accelerated unproven outcome final while the default can still change. Jury rulings are covered by this central guard; a jury cannot turn a paid Tier-1 ruling into an unproven one here anyway, because the majority is checked against the evidence.
- New internal helper `_default_final`: true only when the default is not contested and the declared installment is final unpaid, or still pending after its proof deadline (so no proof can reverse it).
- A final default can no longer be contested or reversed, so no accelerated negative ruling can ever depend on a default that later changes. If the default is contested or reversed, the later installments simply lose acceleration and keep their normal windows.
- Interface and storage are unchanged (`tools/compat_check.py` against 0.2.19: compatible, 35 public methods, 16 storage fields). `index.html` is unchanged.
- Tests: 18 new tests in `tests/test_v0220_regressions.py` (including settlement after a reversed default); against the 0.2.19 contract 16 of them fail. One existing test (`test_reversal_only_concerns_the_declared_installment`) used a payment dated after the verification time and so passed only by accident through the flawed path; it now uses a valid earlier payment and asserts the paid ruling. 557 tests pass on both contract files.
- Later run by hand on GenLayer Studio at `0x2655e017506128d9F9F2A60dc9f4CE08338Fdf33` (see TEST_REPORT.md).

## 1.0.0

First tagged release. The contract code is byte-identical to 0.2.19 (`contract.py` and `contract_deploy.py` unchanged); the version number only labels the first public release. Changes since 0.2.19: the deployed contract address is set as the default in `index.html`, and the version labels in `VERSION` and `README.md`.

Verification: 539 offline stub tests pass on both contract files. A full agreement lifecycle (three installments: on time with a jury-confirmed appeal, paid in the cure period, and unproven with a declared default) was run on GenLayer Studio and settled as GRADUATED with a balanced accounting view. Behavior beyond GenLayer Studio is untested.

## 0.2.19

Targeted hardening of the Blockscout transaction parser (`_digits`, `_json_int`, `_erc20_transfer`, `_extract_tx`; contract lines 156-292 only). Checked against the official Blockscout v2 OpenAPI schema (`blockscout/blockscout-api-v2-swagger`, `swagger.yaml`, commit `bfc604de`, 2025-11-28). No storage, interface, frontend, appeal, settlement, breach, jury, deadline or evidence-integrity changes (`tools/compat_check.py` against v0.2.18: compatible; `index.html` identical).

### Transaction record (schema `Transaction`)
- `confirmations` must be a JSON integer (schema `integer`). v0.2.18 also accepted digit strings. `0` stays valid (the record parses but is not final).
- `token_transfers_overflow` is required and must be a boolean. v0.2.18 defaulted a missing field to `false`.
- `token_transfers` is required and must be an array (the schema does not mark it nullable). v0.2.18 treated a missing or null list as empty. An empty array stays valid.
- `value` must be a digit string (schema `string`). v0.2.18 also accepted JSON integers. `"0"` stays valid.

### Token transfer (schema `TokenTransfer`, `TotalERC20`, `TokenInfo`)
- `block_hash`, `from`, `log_index`, `to`, `token`, `total`, `transaction_hash`, `type` and `token_type` are all required. v0.2.18 checked `type`, `token_type` and `transaction_hash` only when present.
- `log_index` must be a JSON integer (`0` valid); `block_hash` must be `0x` + 64 hex.
- `total.decimals` and `token.decimals` are both required digit strings and must be equal. v0.2.18 accepted decimals from either one alone.
- `total.value` must be a digit string (`"0"` valid); JSON integers are rejected.
- Two ERC-20 transfers with the same `log_index` make the whole record ambiguous; it is rejected.
- The stored transfer facts keep their v0.2.18 shape (`log_index` is checked and then dropped).

### Schema notes
- The swagger lists `address` under `TokenInfo.required` but defines only `address_hash` as a property; live Base Sepolia responses carry `address_hash`. The contract keeps reading `address_hash`.
- Schema-required Transaction fields the contract does not use (for example `fee`, `gas_used`, `method`) are not checked, so unrelated schema drift cannot block payments.

### Tests
- New `tests/test_v0219_regressions.py` (25 tests).
- Three v0.2.18 tests now assert the stricter behavior (they were not removed): `test_decimals_only_on_the_token_are_enough` (decimals on the token alone are now rejected), `test_confirmations_threshold` (string confirmations now rejected; integer thresholds unchanged), `test_null_transfer_list_is_an_empty_list` (null list now rejected; empty list still valid).
- The fuzz test copies each junk value before inserting it (it could build a circular object, a harness bug; seed and case count unchanged).
- The transaction fixture gains `block_hash`, as in real responses.

## 0.2.18

Hardening pass on v0.2.17. No storage, interface or frontend changes (checked with `tools/compat_check.py` against the frozen v0.2.17 tree).

### ERC-20 transfer classification (`_erc20_transfer`)
- A token transfer counts only when `token.type` is exactly `"ERC-20"`. Missing, null, empty, differently cased (`erc-20`), unhyphenated (`ERC20`), non-string and other standards (`ERC-721`, `ERC-1155`, ...) are rejected.
- When the item also carries `token_type`, it must be `"ERC-20"`; when it carries `type`, it must be `"token_transfer"` (mints, burns and spawns are rejected); when it carries `transaction_hash`, it must equal the record's hash.
- Decimals are required. v0.2.17 defaulted missing decimals to `0`, which would have counted 100 base units as 100 tokens. `total.decimals` and `token.decimals` must agree when both are present, and at most 36 is accepted.
- `total.value` must be a digit string (or a non-negative JSON integer); floats, signs, exponents, booleans, blanks and non-ASCII digits are rejected.
- `from`, `to` and `token.address_hash` must be well-formed 20-byte addresses inside Blockscout address objects. The legacy `token.address` fallback is removed. A non-string `symbol` is rejected.

### Strict transaction records (`_extract_tx`)
- Required with the expected JSON types: `hash`, `status`, `result`, `timestamp` (ISO-8601 string), `from`, `to` (address object, or null for contract creation), `value` (digit string) and `confirmations` (integer). No missing field is replaced by a default.
- Numeric epoch timestamps are rejected instead of being converted with a guessed seconds/milliseconds unit. Blockscout v2 always sends ISO strings.
- `status` must be exactly `"ok"` and `result` exactly `"success"` (no case folding). `token_transfers_overflow` must be a boolean. `token_transfers` must be a list or null.
- Field names and types were checked against a live Base Sepolia Blockscout record (transaction `0xcaa9807c12198972ee522349511849e56acf8d7030eb94e1e8bcf0b40ec5afc7`).

### Network fetches
- Evidence pages and drand relays are fetched with `gl.nondet.web.get` instead of `gl.nondet.web.render`. In the current GenVM source, `get` goes through the web module's request client, whose DNS resolver drops non-globally-routable addresses (also against DNS rebinding) and whose redirect policy refuses private IP-literal hops; `render` goes through the headless-browser service, which only checks scheme, port and TLD. Only HTTP 200 with a UTF-8 body of at most 2,000,000 bytes is accepted.

### Unchanged on purpose
- Payment claims, appeals, contested defaults, deadlines, settlement and penalties: the new interaction tests pass on v0.2.17 unchanged, so no behavior was changed there.
- Drand BLS signatures are still not verified on chain (no supported primitive in the runtime; see SECURITY_REVIEW.md).

### Tests and tooling
- `tests/test_v0218_regressions.py` (43 tests), including a 1,500-case malformed-record fuzz test.
- The test stub gains `gl.nondet.web.get` and `Response`; the shared explorer mock now fails any test in which the contract calls `render`.
- `tools/compat_check.py` compares public interfaces, storage fields, record keys and frontend calls against a baseline tree.

## 0.2.17

### Payment verification
- Text pages can no longer prove a payment. When `require_structured_proof` is false, the model's reading of a text page is recorded as an advisory note in the reasoning; the ruling stays `NOT_PROVEN` unless an explorer transaction record proves the payment. Only the leader asks the model; validators do not, and the advisory value is constrained to a fixed set.
- Transaction records must contain `hash`, `status`, `result`, `timestamp`, `from` and `to`; `result` must be `success`, `token_transfers_overflow` must not be true, and there must be at least 5 confirmations.
- Token transfers without a `total.value`, or with a token type other than ERC-20, are ignored.
- A record counts only when its hash equals the hash in the URL path it was fetched from, and only when its timestamp is not later than the transaction time.
- With `min_evidence_sources = 2`, a payment counts only when both sources return identical transaction facts.

### Appeals and payment claims
- When the jury-verified ruling settles on a different transaction hash than Tier 1, the stale claim is released and the new one recorded. Claims owned by another installment are never released.
- A final unpaid ruling releases any claim the installment held.

### Defaults (breach)
- A paid Tier-1 ruling on the declared installment no longer reverses the default. It marks the default as contested, which suspends acceleration of later installments.
- The default is reversed only when the paid ruling becomes final, through any finalization path. If the final ruling is unpaid, the default is restored with a fresh post-default proof window.
- The wrongful-default slash is charged at settlement, only for reversals that became final.
- A declared default now accelerates only installments after the declared one. Earlier installments keep their own deadlines. Views report the effective deadline as `proof_deadline` and the original as `scheduled_proof_deadline`.
- Settlement first finalizes rulings whose appeal window has closed, then evaluates the agreement. It refuses while a default is contested.

### Randomness (drand)
- The beacon is fetched from relays addressed by the pinned League of Entropy default chain hash. Each relay's `/info` must match the chain hash, period and genesis time.
- The round must match; `signature` and `previous_signature` must be 96-byte hex values, and `randomness` must equal `sha256(signature)`. At least two relays must return the identical round.

### Time
- `_now_utc` no longer falls back to the local system clock. Writes fail without the transaction timestamp; views degrade (`overdue` becomes null).

### Amounts
- Exactly one well-formed amount is accepted: commas only as thousands separators, no leading zeros, at most 18 decimals, at most one space before an optional symbol of up to 12 letters. The same parser is used for validation and for judging.

### Jury selection
- Every eligible juror enters the pool snapshot; the previous cut to the 100 largest stakes is removed. Selection stays stake- and reputation-weighted.

### URLs and SSRF
- Evidence hosts are matched exactly. IP literals, numeric and hex host forms, hostnames embedding an IPv4 address (dotted or dashed), single-label names and private or reserved suffixes are refused.
- Evidence URLs must be plain ASCII https without credentials, query, fragment, percent escapes, backslashes or whitespace, on port 443.
- Structured agreements accept only `/api/v2/transactions/0x<64 hex>` paths.

### Evidence integrity
- The unbound `full_content_sha256` field is removed. Raw explorer JSON contains continuously changing fields, so its hash cannot be checked under consensus, and storing an unchecked leader value was misleading.
- Each frozen page is now bound: its excerpt hash must match its content, a transaction page's content must be exactly the canonical JSON of its facts, and the facts' hash must match the URL.
- The evidence root covers the whole manifest and is rechecked before any jury verification.

### Frontend
- Shows contested defaults, effective deadlines and the new proof-link rules; checks proof links client-side before sending.

## 0.2.16

Baseline kept unchanged in `InstallPact-v0.2.16.zip`.
