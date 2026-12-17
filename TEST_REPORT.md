# InstallPact 0.2.20 test report

**All results below come from offline tests with a stub of the GenLayer SDK, mocked web responses and a mocked LLM. No test ran on a real GenLayer network, Studio or testnet.** Python 3.13 unless stated.

## Commands and results

| # | Command (run in the project root) | Result |
|---|---|---|
| 1 | `python3 -m unittest discover -s tests` | Ran 550, OK (0 failures, 0 errors) |
| 2 | `IP_CONTRACT="$PWD/contract_deploy.py" python3 -m unittest discover -s tests` | Ran 550, OK (0 failures, 0 errors) |
| 3 | `python3.11/3.12/3.13 -c "compile(open(F).read(), F, 'exec')"` for `contract.py`, `contract_deploy.py` | 6 of 6 OK |
| 4 | `python3 tools/build_deploy.py --check` | exit 0 (deploy file equals build output) |
| 5 | `python3 tools/compat_check.py <v0.2.19 dir> .` | 35 public methods, 16 storage fields, 29 frontend calls: compatible, exit 0 (baseline: v0.2.19) |
| 6 | `cmp index.html <v0.2.19>/index.html` | identical |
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
| test_v0220_regressions.py | 11 | OK | OK |
| test_views_text.py | 32 | OK | OK |
| **Total** | **550** | **550 / 0 failed** | **550 / 0 failed** |

## Against the 0.2.19 contract

| Command | Result |
|---|---|
| `IP_CONTRACT=<v0.2.19>/contract.py python3 -m unittest discover -s tests -p "test_v0220*"` | Ran 11: 10 fail on 0.2.19 (the flaw), 1 passes (`test_contested_default_also_blocks_the_early_unproven_ruling`, which 0.2.19 already handled). |

## Against the frozen v0.2.18 contract

| Command | Result |
|---|---|
| `IP_CONTRACT=<v0.2.18>/contract.py python3 -m unittest discover -s tests -p "test_v0219*"` | Ran 25: 12 failures, 13 pass. The 12 are exactly the loosened rules; the 13 cover valid responses (unchanged behavior) and cases v0.2.18 already rejected. |
| `IP_CONTRACT=<v0.2.18>/contract.py python3 -m unittest discover -s tests` | Ran 539: 15 failures = the 12 above + the 3 v0.2.18 tests now asserting stricter behavior (`test_decimals_only_on_the_token_are_enough`, `test_confirmations_threshold`, `test_null_transfer_list_is_an_empty_list`). No other test changed outcome. |

## Not run

- pyflakes, pylint: not installed, and no package network in this environment.
- Any GenLayer Studio, testnet or mainnet execution.
