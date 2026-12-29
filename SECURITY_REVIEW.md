# InstallPact 0.2.23 security review

Scope: schema-strict validation of Blockscout transaction responses, on top of the frozen v0.2.18 baseline. Code review plus mocked tests only; nothing ran on a GenLayer network.

## Fixed in 0.2.23

| 0.2.21 behavior | Risk | 0.2.23 |
|---|---|---|
| A final default shortened later proof deadlines to one window after it became final, even when it was declared after that moment | A payee who declared late closed a later installment whose own proof window was still open, and settlement could credit its stake share to the payee at once | A default no longer changes any deadline, ruling or settlement share. The acceleration code is removed |
| An evidence page that could not be fetched counted as an empty page | A permissionless verification during an explorer outage ruled a paid installment unproven; past the proof deadline neither a new proof nor an appeal could correct it | No unproven ruling while a page is unavailable; the proof stays submitted and can be verified later, or expires after three windows |

All three review findings came from the acceleration, so it was removed instead of adjusted. `test_v0222_default_independence.py` covers the three scenarios and replays random histories with and without default declarations; every call result, installment state and settlement count must match, except the slash for a wrongful default.

Trade-offs: after a default, settlement waits for the remaining schedule, and a declaration gives the payee no financial advantage while it carries the slashing risk.

Source: third steward review for the first row, an external review for the second. The first row was checked by hand on GenLayer Studio, the second in offline tests only (see TEST_REPORT.md).

## Fixed in 0.2.21

| 0.2.20 behavior | Risk | 0.2.21 | Tests failing on 0.2.20 |
|---|---|---|---|
| A provisional default shortened the proof deadline of every later installment to one window after the declaration | If the default was contested and reversed after the later installment's original deadline, the payer could not file the blocked proof and settlement gave the installment's stake share to the payee | Deadlines are shortened only once the default is final, and the shortened window starts at finality | `test_v0221_regressions.py` (8 of 11) |

Source: second steward review of the 1.0.0 submission. Checked by hand on GenLayer Studio (see TEST_REPORT.md).

## Fixed in 0.2.20

| 0.2.19 behavior | Risk | 0.2.20 | Tests failing on 0.2.19 |
|---|---|---|---|
| A provisional default let a later, non-qualifying proof be ruled NOT_PROVEN (inside or after its cure window), expire as unverified, or finalize while the default could still be contested and reversed | If the default was then contested and reversed, the later installment stayed unpaid and a real on-time payment could not be proven; its stake share went to the payee | The early unproven ruling waits until the default is final; a final default cannot be reversed | `test_nonqualifying_later_proof_is_refused_while_the_default_is_provisional`, `test_reversed_default_leaves_the_later_installment_provable`, `test_final_default_allows_the_early_unproven_ruling` |

Source: steward review of the 1.0.0 submission. Checked by hand on GenLayer Studio with 0.2.20 (see TEST_REPORT.md).

## Fixed in 0.2.19

| v0.2.18 behavior | Risk | 0.2.19 | Tests failing on v0.2.18 |
|---|---|---|---|
| `confirmations` accepted as a digit string | Lax typing; differs from schema `integer` | JSON integer only | `test_confirmations_wrong_types` |
| Missing `token_transfers_overflow` treated as `false` | A response truncated or missing the flag could be read as a complete transfer list | Required boolean | `test_overflow_missing` |
| Missing or null `token_transfers` treated as `[]` | Incomplete response accepted | Required array; empty array valid | `test_token_transfers_missing`, `test_token_transfers_null` |
| `value` accepted as a JSON integer | Lax typing | Digit string only | `test_value_is_a_string_in_the_schema` |
| TokenTransfer `type`, `token_type`, `transaction_hash` checked only when present; `block_hash`, `log_index` unchecked | A partial transfer item could qualify | All schema-required fields present and typed | `test_every_required_field`, `test_log_index_wrong_types`, `test_block_hash_malformed` |
| Decimals from either `total` or `token` alone | Amount scale from a single, possibly absent source | Both required and equal | `test_token_decimals_required_and_typed`, `test_total_decimals_must_be_a_string` |
| `total.value` accepted as a JSON integer | Lax typing | Digit string only | `test_total_value_must_be_a_string` |
| Duplicate `log_index` accepted | Ambiguous record | Record rejected | `test_duplicate_log_index_makes_the_record_ambiguous` |

## Remaining limitations (unchanged by this release)

1. **Explorer data is not cryptographic proof.** The contract trusts what the allowed Blockscout host returns. A compromised or misconfigured explorer can produce a false record that passes every check.
2. **Drand BLS signatures are not verified on chain.** The GenVM runner has no BLS/pairing primitive. Enforced instead: pinned chain hash, period and genesis; exact round; well-formed signatures; `randomness == sha256(signature)`; two relays agreeing; independent validator fetches with strict equality. Residual risk: coordinated relay forgery could bias jury selection.
3. **SSRF protection is runtime-dependent.** URL shape, exact public hosts, port 443 and the transaction path are enforced in the contract; DNS-level filtering and the redirect policy come from the GenVM web module's `get` client (seen in GenVM source), and whether Studio/testnet nodes run that version cannot be verified from the contract. Up to 10 redirects to public hosts are followed and the final URL is not visible.
4. **Schema drift.** If Blockscout changes a type (for example makes `confirmations` a string), valid payments will fail closed until the contract is updated. This is deliberate.
5. **Schema inconsistency.** The swagger requires `TokenInfo.address` but defines `address_hash`; the contract follows the defined property and live data.
6. **Confirmation threshold.** Near 5 confirmations validators may disagree; retry resolves it.
7. **Jury pool storage** grows with the number of eligible jurors (since 0.2.17).
8. **Limited live validation.** `gl.nondet.web.get` and the parser ran against real Base Sepolia Blockscout responses in manual GenLayer Studio runs. One jury-confirmed appeal was run on Studio with the 1.0.0 contract; later versions exercised appeals, jury rulings and drand only in mocks. Nothing has run on a testnet or mainnet.
