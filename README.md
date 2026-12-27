# InstallPact

Version 1.0.3 (contract 0.2.22). A dispute protocol for an agreement paid in N on-chain installments, written as a GenLayer Intelligent Contract.

One party (the payee) stakes GEN and fixes the whole payment schedule at creation: receiving address, payer address, token, amount per installment, due time per installment, grace period and the explorer domains that count as evidence. The other party (the payer) matches the stake exactly. Each installment is then proven from explorer transaction JSON with integer math, and the stakes settle in proportion to how many installments were actually paid.

## What is different from a one-shot escrow

- Many small claims instead of one: every installment has its own ruling, appeal window and jury.
- Graduated settlement: k of N proven installments settle proportionally from the stakes.
- Cure period: a payment made after the due time but inside the grace period still counts, with a small penalty to the payee.
- A payment hash can settle only one installment of one agreement, ever.
- A declared default is a public record only: it never changes the deadline, ruling or settlement share of any installment.
- A wrongful default declaration is slashed: if the payee declares a default and the installment is later proven paid, 30% of the payee stake goes to the payer.

## Files

| File | Purpose |
| --- | --- |
| `contract.py` | Documented source of the contract |
| `contract_deploy.py` | Same code without comments or docstrings, for GenLayer Studio |
| `tools/build_deploy.py` | Regenerates `contract_deploy.py` from `contract.py` (`--check` verifies it) |
| `index.html` | Single-file frontend |
| `tests/` | Offline tests with a stub of the GenLayer SDK |
| `ARCHITECTURE.md` | Design, state machine and limitations |

## Run the tests

```
python3 -m unittest discover -s tests
IP_CONTRACT=contract_deploy.py python3 -m unittest discover -s tests
```

No packages are needed.

## Frontend

Open `index.html`. Set the contract with `?contract=0x...` or fill `DEFAULT_CONTRACT_ADDRESS` in the file after deployment. It connects to GenLayer Studio with a browser wallet, a private key or a throwaway test session.

## License

MIT
