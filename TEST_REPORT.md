# InstallPact 0.2.23 test report

**The automated results below come from offline tests with a stub of the GenLayer SDK, mocked web responses and a mocked LLM.** The manual GenLayer Studio runs are reported separately in the "Live" sections. Python 3.13 unless stated.

## Commands and results

| # | Command (run in the project root) | Result |
|---|---|---|
| 1 | `python3 -m unittest discover -s tests` | Ran 561, OK (0 failures, 0 errors) |
| 2 | `IP_CONTRACT="$PWD/contract_deploy.py" python3 -m unittest discover -s tests` | Ran 561, OK (0 failures, 0 errors) |
| 3 | `python3.11/3.12/3.13 -c "compile(open(F).read(), F, 'exec')"` for `contract.py`, `contract_deploy.py` | 6 of 6 OK |
| 4 | `python3 tools/build_deploy.py --check` | exit 0 (deploy file equals build output) |
| 5 | `python3 tools/compat_check.py <v0.2.21 dir> .` | 35 public methods, 16 storage fields, 29 frontend calls: compatible, exit 0 (baseline: v0.2.21) |
| 6 | Differential test with 6,000 seeds (400 in the suite): random histories with and without default declarations | same call results, installment states and settlement counts |
| 7 | AST checks (closures without `self`, no undefined names, no duplicate definitions, ASCII only) | all clean |

## Per file (source / deploy)

| File | Tests | contract.py | contract_deploy.py |
|---|---|---|---|
| test_create_accept.py | 72 | OK | OK |
| test_deploy_file.py | 8 | OK | OK |
| test_helpers.py | 88 | OK | OK |
| test_jury.py | 56 | OK | OK |
| test_proof_verify.py | 73 | OK | OK |
| test_settlement.py | 63 | OK | OK |
| test_v0217_regressions.py | 79 | OK | OK |
| test_v0218_regressions.py | 43 | OK | OK |
| test_v0219_regressions.py | 25 | OK | OK |
| test_v0220_regressions.py | 5 | OK | OK |
| test_v0221_regressions.py | 4 | OK | OK |
| test_v0222_default_independence.py | 6 | OK | OK |
| test_v0223_unavailable_evidence.py | 7 | OK | OK |
| test_views_text.py | 32 | OK | OK |
| **Total** | **561** | **561 / 0 failed** | **561 / 0 failed** |

## Against the 0.2.21 contract

`IP_CONTRACT=<v0.2.21>/contract.py python3 -m unittest discover -s tests -p "test_v0222*"`: all 6 tests fail on 0.2.21, including the late-declaration scenario of the third review and 78 of the 400 random histories. (The review 1 test fails there only on the error message; 0.2.21 already refused that ruling.)

The sections below for older baselines were recorded with the test files of version 1.0.2.

## Against the 0.2.20 contract

| Command | Result |
|---|---|
| `IP_CONTRACT=<v0.2.20>/contract.py python3 -m unittest discover -s tests -p "test_v0221*"` | Ran 11: 8 fail on 0.2.20 (6 failures, 2 errors), 3 pass (cases 0.2.20 already handled). |

## Against the 0.2.19 contract

| Command | Result |
|---|---|
| `IP_CONTRACT=<v0.2.19>/contract.py python3 -m unittest discover -s tests -p "test_v0220*"` | Ran 18: 16 fail on 0.2.19 (the flaw), 2 pass (cases 0.2.19 already handled). |

## Against the frozen v0.2.18 contract

| Command | Result |
|---|---|
| `IP_CONTRACT=<v0.2.18>/contract.py python3 -m unittest discover -s tests -p "test_v0219*"` | Ran 25: 12 failures, 13 pass. The 12 are exactly the loosened rules; the 13 cover valid responses (unchanged behavior) and cases v0.2.18 already rejected. |
| `IP_CONTRACT=<v0.2.18>/contract.py python3 -m unittest discover -s tests` | Ran 539: 15 failures = the 12 above + the 3 v0.2.18 tests now asserting stricter behavior (`test_decimals_only_on_the_token_are_enough`, `test_confirmations_threshold`, `test_null_transfer_list_is_an_empty_list`). No other test changed outcome. |

## Live GenLayer Studio run (contract 0.2.23)

Run by hand on GenLayer Studio on 29 December 2026, contract `0x03a28DB9276Ab1cCB13Ca847e1F018eE471FD207`. Two agreements, 2 installments each, stake 30 GEN per side, first_due 16:10, interval 1800 s, grace 300 s, window 600 s. Evidence: Base Sepolia transactions of 0.000001 ETH read through Blockscout JSON. Studio only, not an audit and not a claim of production readiness. Explorer data is not cryptographic proof. All times are UTC.

### ag_0: late default declaration (third review)

| Step | Result |
|---|---|
| No proof for installment 1; payee declares default at 16:38:13, later than its proof deadline (16:25) plus one window (16:35) | SUCCESS |
| `get_installment` for installment 2 | `proof_deadline` 16:55, equal to the scheduled deadline, status pending |
| Payee calls `settle_agreement` at 16:40:52 | ERROR "Installment 1 is not final yet" (zero-based index) |
| Payer proves installment 2, verified | PAID_ON_TIME |
| Settle after the appeal window | GRADUATED, 1 on time, 1 unproven, to payee 45, to payer 15 |

An offline replay of the same relative timing on 0.2.21 settles the agreement at once as DEFAULTED with 2 unproven.

### ag_1: provisional default, then reversed (first and second review)

| Step | Result |
|---|---|
| Unrelated older payment submitted for installment 1 and verified; payee declares default | SUCCESS |
| Valid payment submitted for installment 1 and verified | default contested |
| Unrelated older payment submitted for installment 2 and verified at 16:25:52, before its due time | ERROR "Payment is not proven yet; the payment window is still open, submit better proof or wait" |
| Finalize installment 1 | `breach` = null, `reversed_defaults` = [0] |
| Valid payment submitted for installment 2 and verified | PAID_ON_TIME |
| Settle after the appeal window | FULFILLED, 2 on time, 0 unproven, payee stake slashed 9 GEN (to payee 21, to payer 39) |

One more payee call returned ERROR between the two settlements; its message was not captured. After both `withdraw` calls, `get_accounting` returned balanced, with balance, escrow, pending, jurors and bonds all 0.

Not exercised on Studio with this version: appeals and jury rulings, drand, and the refusal to rule while an evidence page is unavailable (offline tests only).

## Live GenLayer Studio run (contract 0.2.21, before the 0.2.23 fix)

Run by hand on GenLayer Studio on 22 December 2026, contract `0x206dA1ef57C466C458f492C245567e70b85D2391`. Three agreements, 2 installments each, stake 30 GEN per side. Evidence: Base Sepolia transactions of 0.0001 ETH read through Blockscout JSON. This is a Studio run only, not an audit, and not a claim of production readiness. Explorer data is not cryptographic proof. All times are UTC.

### ag_2: a later installment proven while the default is provisional, then the default reversed

first_due 16:15, interval 1200 s, grace 900 s, window 1500 s.

| Step | Result |
|---|---|
| Unrelated older payment submitted for installment 1, verified; payee declares default | SUCCESS |
| `get_installment` for installment 2 after the declaration | `proof_deadline` 17:15, equal to the scheduled deadline |
| Valid payment submitted for installment 1, not yet verified (default still provisional) | SUCCESS |
| Proof for installment 2 submitted at about 17:03 | SUCCESS |
| Verify both installments | PAID_ON_TIME, default contested |
| `settle_agreement` inside the appeal windows | ERROR |
| Finalize both installments | SUCCESS |
| Settle | FULFILLED, 2 on time, 0 unproven, `reversed_defaults` = [0], `breach` = null, payee stake slashed 9 GEN (to payee 21, to payer 39) |

An offline replay of the same relative timing gives the same result on 0.2.21. On 0.2.20 the installment 2 proof is refused with "proof deadline ... has passed".

### ag_0 and ag_1: final default

| Step | Result |
|---|---|
| ag_0: default declared on installment 1; `get_installment` for installment 2 | `proof_deadline` stays at the scheduled 16:15 |
| ag_1: default declared, installment 1 finalized unproven | installment 2 `proof_deadline` shortened from 16:00 to 15:43:27 |
| ag_1: late proof for installment 2 | ERROR |
| ag_1: settle while installment 2 held an unverified proof | ERROR "Installment 1 is not final yet" |
| ag_1: verify installment 2, then settle | DEFAULTED, 2 unproven |
| ag_0: settle | DEFAULTED, 2 unproven |

Operator error, recorded for completeness: a proof meant for ag_0 installment 1 was submitted to ag_1 installment 2, and the ag_0 deadline then passed. The reversal scenario was therefore not completed on ag_0 and was repeated as ag_2.

After both `withdraw` calls, `get_accounting` returned balanced, balance 0, pending 0.

Not exercised on Studio: appeals and jury rulings, drand. One further payee call returned ERROR after the finalize steps on ag_2; its message was not captured. Messages of other ERROR rows are quoted only where they were read.

## Live GenLayer Studio run (contract 0.2.20, before the 0.2.21 fix)

Run by hand on GenLayer Studio, contract `0x2655e017506128d9F9F2A60dc9f4CE08338Fdf33`, agreement `ag_0`, 2 installments, stake 30 GEN, interval 1800 s, grace 900 s, window 1200 s. Evidence: three Base Sepolia transactions read through Blockscout JSON. This is a Studio run only, not an audit, and not a claim of production readiness. Explorer data is not cryptographic proof.

| Step | Result |
|---|---|
| Deploy, create (30 GEN), accept (30 GEN) | SUCCESS |
| Proof for installment 1 outside its window, verify | NOT_PROVEN |
| Payee declares default on installment 1 | SUCCESS |
| Proof for installment 2 submitted while the default is provisional | SUCCESS |
| Verify installment 2 (would be an accelerated unproven outcome) | ERROR, refused as intended |
| Later on-time proof for installment 1, verify | PAID_ON_TIME, default becomes contested |
| Finalize installment 2 and settle while contested | both ERROR |
| Finalize installment 1 after its appeal window | final PAID_ON_TIME, default reversed (`reversed_defaults` = [0], `breach` = null) |
| Proof for installment 2 (on time), verify, finalize after its appeal window | PAID_ON_TIME, final PAID_ON_TIME |
| Settle | FULFILLED, 2 on time, 0 unproven, payee stake slashed 9 GEN |
| Withdraw payee / payer | 21 GEN / 39 GEN |
| Accounting after withdrawals | balanced, balance 0, pending 0 |

Negative calls that returned ERROR as expected: `declare_default` by the payer, `declare_default` on a proven installment, `finalize_installment` and `settle_agreement` inside an open appeal window, `withdraw` with nothing to withdraw, `submit_proof` on a ruled installment, and a second `settle_agreement`, `withdraw` for the payee and `withdraw` for the payer after settlement.

The same scenario fails on 0.2.19 offline at the proof submission of the later installment, which is the flaw fixed in 0.2.20.

## Not run

- pyflakes, pylint: not installed, and no package network in this environment.
- Any testnet or mainnet execution. The live runs above are Studio only.
