# InstallPact architecture

## Roles

- Payee: creates the agreement, stakes S GEN, receives the installments off-chain (on an EVM chain).
- Payer: accepts by matching S exactly, pays the installments.
- Jurors: stake GEN, are drawn per appealed installment.
- Anyone: can verify proofs, finalize, settle and run recovery calls.

## Anchored schedule

Fixed at creation and never changed: payer (GenLayer address), receiving address, payer EVM address, token contract (empty means the native coin), amount per installment, first due time, interval, grace, window, allowed evidence domains, cure penalty, minimum evidence sources and whether structured proof is required.

Window of installment i: `(due(i-1), due(i)]`, the first one starts at creation. Cure period: `(due(i), due(i)+grace]`. Proof deadline: `due(i)+grace+window`.

`window_seconds` scopes the proof, appeal, commit and reveal windows of an agreement. Recovery calls open after 3 windows.

## Evidence hosts

Allowed evidence hosts are full public hostnames (for example `base-sepolia.blockscout.com`) and are matched exactly, never by suffix, so a payment on another chain served by a sibling subdomain cannot count. IP literals, single-label names, private or reserved suffixes (`localhost`, `.internal`, `.local` and similar), credentials in URLs and ports other than 443 are refused. A transaction record only counts when its hash appears in the URL it was fetched from.

## Tier 1: proof (code first)

`submit_proof` (payer only, at most 2 URLs on different registrable domains, at most 3 attempts) then `verify_installment` (anyone). Leader and validators fetch the explorer JSON, extract transaction facts (hash, status, timestamp, from, to, token transfers) and apply pure integer rules: success status, payment from the payer address to the receiving address, token matches, amount at least the installment amount, timestamp inside the window. Validators re-derive the categorical ruling and must match exactly. Rulings: `PAID_ON_TIME`, `PAID_IN_CURE`, `NOT_PROVEN`.

Text pages never prove a payment. On agreements with `require_structured_proof = false`, the leader may ask the model to read a text page once a code gate passes (receiver, payer and amount appear on it); the answer is stored only as an advisory note and the ruling stays `NOT_PROVEN`. Validators do not call the model.

A transaction record must have every required field with the expected JSON type, `status = ok`, `result = success`, no truncated transfer list, at least 5 confirmations, a hash equal to the one in its URL and a timestamp not after the transaction time. With two required sources both must return identical facts. Record and transfer fields follow the Blockscout v2 OpenAPI schema (required fields and JSON types; see CHANGELOG 0.2.19). A token transfer counts only when it is explicitly ERC-20 (`token_type` and `token.type`), with equal `total.decimals` and `token.decimals`, well-formed addresses, a digit-string value and a unique `log_index`.

The payment-claim ledger is applied after consensus: a hash already claimed by another installment or agreement is skipped.

## Tier 2: jury

Either party may appeal a ruling inside the appeal window with a bond. The juror pool is snapshotted at appeal time, the jury of 5 is drawn from a drand round that did not exist yet, then commit, reveal. A strict majority stands only if validators re-derive the same ruling from the frozen evidence (never a fresh fetch). Otherwise the Tier-1 ruling stands, the bond is refunded and only non-revealers are slashed.

## Default and settlement

A paid Tier-1 ruling on the declared installment only marks the default as contested, which stops acceleration. The default is reversed when that ruling becomes final and restored, with a fresh window, if the final ruling is unpaid. An uncontested default shortens deadlines only for installments after the declared one, and only once it is final; while it is provisional every later installment keeps its scheduled proof deadline, and the shortened window of one proof window starts when the default became final. No negative outcome for such an installment is created or finalized until the default is final, that is, not contested and the declared installment is final unpaid or still pending after its proof deadline: an unproven ruling, an unverified-proof expiry and the finalization of a stored unproven ruling all wait, and the proof stays submitted. A final default cannot be reversed, so no outcome ever depends on a default that later changes. The guard sits in `_finalize_inst`, which every finalization path (manual, jury, stuck-appeal timeout, settlement, unverified expiry) goes through.


`declare_default` (payee only) after the proof deadline of an unpaid installment. It ends the schedule; installments proven afterwards inside the post-default window still count. If the declared installment is later ruled paid, the declaration is lifted at once so the schedule continues, and the agreement records it. At settlement, 30% of the payee stake goes to the payer for every such installment whose FINAL ruling is paid (capped at the whole stake), so a paid ruling overturned on appeal never costs the payee.

Settlement splits each installment's share `stake // N` of the payer stake: on time returns it to the payer, cure gives the payee the cure penalty share, not proven gives all of it to the payee.

A submitted proof that never reaches validator consensus is closed by `expire_unverified` as NOT_PROVEN after three windows. Only the payer submits proof, so an unverifiable proof is the payer's burden; otherwise a payer could submit a constantly changing page and escape the unpaid share. On structured-proof agreements, pages that are not transaction records are reduced to an empty excerpt before consensus, so they cannot stall verification at all.

When an installment's final ruling is not paid, any payment claim it held is released, so that transaction can still prove the installment it really belongs to. The payee stake returns to the payee minus any slash. Rounding dust goes to the payee.

## Accounting

Every wei is in one bucket: pending withdrawals, escrowed stakes, juror stakes or appeal bonds. `get_accounting` reports `balanced` when the buckets equal the contract balance. Payouts are credited, then pulled with `withdraw`.

## Recovery paths

`cancel_agreement`, `expire_unaccepted`, `expire_unverified` (not proven), `expire_stuck_appeal`, `finalize_installment`, `settle_agreement` (which finalizes ruled installments lazily). Invalid payable calls are refunded to the withdrawal ledger instead of reverting.

## Limitations

- The structured path trusts that the allowed explorers report correct transaction JSON.
- Tier 2 re-derives from the same frozen evidence with the same code, so a jury can only change a ruling when the claim ledger changed. The jury is a safeguard against leader manipulation, not a second opinion on facts.
- GenLayer Studio may keep the value of a reverted payable call; the contract avoids reverting on payable paths for that reason.
- The drand beacon is read through a web fetch. Every validator fetches it independently and must return the identical value (`strict_eq`). Relays are addressed by the pinned chain hash, their chain info must match it, the round must match, signatures must be well-formed and randomness must equal sha256(signature), with two relays agreeing. The BLS signature itself is not verified in the contract because the runtime has no pairing library.
- The appeal bond is 20% of the per-installment share. When the jury produces no verified majority the bond is refunded, so an appeal can delay one installment by up to the recovery timeout at no cost beyond locked capital.
- JavaScript-rendered explorer pages are invisible; use API JSON endpoints.

- Fetches use `gl.nondet.web.get`. In the current GenVM source this request client filters non-globally-routable addresses at DNS resolution and refuses redirects to private IP literals, and it follows up to 10 redirects to public hosts. The contract cannot see the final URL after a redirect, and whether a given Studio node runs this GenVM version cannot be checked from the contract.
- The 5-confirmation rule reads a growing counter; right at the threshold validators may disagree and the call can simply be retried.
- Every eligible juror is stored in the appeal's pool snapshot, so storage per appeal grows with the number of registered jurors.
