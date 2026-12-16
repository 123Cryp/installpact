"""
Shared test bootstrap: wires up the offline genlayer SDK stub, loads the
contract once (contract.py, or the file named by IP_CONTRACT, which is how
the same suite is run against contract_deploy.py) and provides the helpers
every test file uses.

The contract clock is gl.message_raw["datetime"]; tests move it with
set_now(offset_seconds), an offset from the fixed start time T0.
"""
import datetime as _dt
import hashlib
import importlib.util
import json
import os
import sys
from contextlib import contextmanager
from unittest.mock import patch

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_STUB_DIR = os.path.join(_THIS_DIR, "genlayer_stub")
if _STUB_DIR not in sys.path:
    sys.path.insert(0, _STUB_DIR)

CONTRACT_PATH = os.environ.get("IP_CONTRACT") or os.path.join(os.path.dirname(_THIS_DIR), "contract.py")
_spec = importlib.util.spec_from_file_location("installpact_contract", CONTRACT_PATH)
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)

InstallPact = M.InstallPact
gl = M.gl
Address = M.Address
u256 = M.u256

InstallPact.MIN_STAKE = u256(1)
InstallPact.MIN_JUROR_STAKE = u256(1)
InstallPact.MIN_APPEAL_BOND = u256(1)

T0 = _dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=_dt.timezone.utc)

PAYEE = "0x" + "11" * 20
PAYER = "0x" + "22" * 20
STRANGER = "0x" + "33" * 20
JURORS = ["0x" + hex(0xa0 + i)[2:].rjust(2, "0") * 20 for i in range(10)]

RECV = "0x" + "c1" * 20
PAYER_EVM = "0x" + "d2" * 20
OTHER_EVM = "0x" + "e3" * 20
TOKEN = "0x" + "f4" * 20
OTHER_TOKEN = "0x" + "a5" * 20

STAKE = 1000
FIRST_DUE = 7200
INTERVAL = 3600
GRACE = 600
WINDOW = 600
DOMAINS = "base-sepolia.blockscout.com,api.basescan.org"
BASE = "https://base-sepolia.blockscout.com/api/v2/transactions/"


def set_now(offset_seconds=0):
    gl.message_raw["datetime"] = (T0 + _dt.timedelta(seconds=offset_seconds)).isoformat()


def now_offset():
    return int((M.InstallPact._now_utc() - T0).total_seconds())


def iso(offset_seconds):
    return (T0 + _dt.timedelta(seconds=offset_seconds)).isoformat()


def set_caller(address_str):
    gl.message.sender_address = Address(address_str)


def reset_transfers():
    gl.evm.transfers.clear()


def call_payable(contract, method_name, value, *args, **kwargs):
    """Invoke a payable method as if `value` wei were attached: credited to the
    contract balance first, rolled back if the method raises."""
    gl.message.value = u256(value)
    contract.balance = contract.balance + u256(value)
    try:
        return getattr(contract, method_name)(*args, **kwargs)
    except Exception:
        contract.balance = contract.balance - u256(value)
        raise
    finally:
        gl.message.value = u256(0)


def as_(address, contract, method, *args, **kwargs):
    set_caller(address)
    return getattr(contract, method)(*args, **kwargs)


def pay_as(address, contract, method, value, *args, **kwargs):
    set_caller(address)
    return call_payable(contract, method, value, *args, **kwargs)


def tx_hash(n):
    return "0x" + hashlib.sha256(f"tx{n}".encode()).hexdigest()


def tx_json(n, ts_offset, raw="100000000", frm=PAYER_EVM, to=RECV, token=TOKEN, decimals="6", symbol="USDC",
            status="ok", result="success", native_value=None, extra_tokens=None):
    """A Blockscout v2 transaction record, with the field names verified
    against https://base-sepolia.blockscout.com/api/v2/transactions/<hash>."""
    record = {
        "hash": tx_hash(n), "status": status, "result": result,
        "timestamp": (T0 + _dt.timedelta(seconds=ts_offset)).strftime("%Y-%m-%dT%H:%M:%S.000000Z"),
        "from": {"hash": frm, "is_contract": False}, "to": {"hash": token if token else to, "is_contract": bool(token)},
        "value": str(native_value) if native_value is not None else "0", "confirmations": 12,
        "token_transfers_overflow": False, "token_transfers": [],
    }
    if native_value is not None:
        record["to"] = {"hash": to}
    if token is not None and native_value is None:
        record["token_transfers"].append({
            "from": {"hash": frm}, "to": {"hash": to},
            "token": {"address_hash": token, "symbol": symbol, "decimals": decimals, "type": "ERC-20"},
            "token_type": "ERC-20", "type": "token_transfer", "transaction_hash": tx_hash(n),
            "block_hash": "0x" + hashlib.sha256(f"block{n}".encode()).hexdigest(),
            "total": {"value": raw, "decimals": decimals}, "log_index": 1,
        })
    for extra in (extra_tokens or []):
        record["token_transfers"].append(extra)
    return json.dumps(record)


def url_for(n):
    return BASE + tx_hash(n)


@contextmanager
def explorer(pages, llm=None):
    """Patch web fetches (url -> text) and, optionally, the model answer."""
    def _render(url, mode="text"):
        if os.environ.get("IP_ALLOW_RENDER") == "1" and url in pages and isinstance(pages[url], str):
            return pages[url]
        raise AssertionError("the contract must fetch through gl.nondet.web.get, not render")

    def _get(url, headers=None, sign=False):
        if url not in pages:
            raise RuntimeError("fetch failed")
        page = pages[url]
        if isinstance(page, gl.nondet.web.Response):
            return page
        return gl.nondet.web.Response(200, {}, page.encode("utf-8") if isinstance(page, str) else page)

    patches = [patch.object(gl.nondet.web, "render", side_effect=_render),
               patch.object(gl.nondet.web, "get", side_effect=_get)]
    if llm is not None:
        patches.append(patch.object(gl.nondet, "exec_prompt", side_effect=lambda prompt, response_format="json": llm))
    for p in patches:
        p.start()
    try:
        yield
    finally:
        for p in reversed(patches):
            p.stop()


def make_contract():
    reset_transfers()
    set_now(0)
    return InstallPact()


def register_jurors(c, count=5, stake=100, at=-1000):
    previous = now_offset()
    set_now(at)
    for addr in JURORS[:count]:
        pay_as(addr, c, "register_juror", stake)
    set_now(previous)


def create(c, **over):
    """Create an agreement as the payee with sensible defaults; returns the id."""
    args = dict(
        payer=PAYER, terms="Pay 3 monthly installments of 100 USDC for the audit service",
        receiving_address=RECV, payer_address=PAYER_EVM, amount_per_installment="100 USDC",
        installment_count=3, first_due_iso=iso(FIRST_DUE), interval_seconds=INTERVAL, grace_seconds=GRACE,
        window_seconds=WINDOW, allowed_evidence_domains=DOMAINS, token_contract=TOKEN, cure_penalty_bps=1000,
        min_evidence_sources=1, require_structured_proof=True,
    )
    stake = over.pop("stake", STAKE)
    caller = over.pop("caller", PAYEE)
    args.update(over)
    out = json.loads(pay_as(caller, c, "create_agreement", stake, **args))
    return out["agreement_id"] if out.get("ok") else out


def accept(c, agreement_id, stake=STAKE, caller=PAYER):
    return json.loads(pay_as(caller, c, "accept_agreement", stake, agreement_id))


def active(c, jurors=0, **over):
    """An accepted agreement. Jurors (if any) are registered before acceptance."""
    if jurors:
        register_jurors(c, jurors)
    stake = over.get("stake", STAKE)
    ag = create(c, **over)
    assert isinstance(ag, str), ag
    res = accept(c, ag, stake=stake)
    assert res.get("ok"), res
    return ag


def ag_of(c, agreement_id):
    return json.loads(c.get_agreement(agreement_id))


def inst_of(c, agreement_id, index):
    return json.loads(c.installments[f"{agreement_id}:{index}"])


def view_of(c, agreement_id, index):
    return json.loads(c.get_installment(agreement_id, index))


def due(i):
    return FIRST_DUE + INTERVAL * i


def prove(c, agreement_id, index, n, ts_offset, urls=None, raw="100000000", **kw):
    """Submit proof for one installment and verify it with a mocked explorer.
    The clock is moved to `ts_offset + 5` seconds first (the payment must exist)."""
    set_now(max(now_offset(), ts_offset + 5))
    url = url_for(n)
    as_(PAYER, c, "submit_proof", agreement_id, index, urls or [url])
    with explorer({url: tx_json(n, ts_offset, raw=raw, **kw)}):
        return as_(STRANGER, c, "verify_installment", agreement_id, index)


def finalize_all(c, agreement_id):
    """Move past every appeal window and finalize all ruled installments."""
    ag = ag_of(c, agreement_id)
    for i in range(int(ag["installment_count"])):
        inst = inst_of(c, agreement_id, i) if f"{agreement_id}:{i}" in c.installments else None
        if inst and inst["status"] == "ruled":
            set_now(max(now_offset(), int((M.InstallPact._parse_iso(inst["appeal_deadline"]) - T0).total_seconds())) + 1)
            as_(STRANGER, c, "finalize_installment", agreement_id, i)


def withdraw(c, address):
    reset = len(gl.evm.transfers)
    as_(address, c, "withdraw")
    return int(gl.evm.transfers[-1]["value"]) if len(gl.evm.transfers) > reset else 0


def balanced(c):
    return json.loads(c.get_accounting())


def commit_hash(vote, salt, juror, agreement_id, index):
    return hashlib.sha256(f"{vote}:{salt}:{juror.lower()}:{agreement_id}:{index}".encode()).hexdigest()


def appeal_installment(c, agreement_id, index, by=PAYER):
    inst = inst_of(c, agreement_id, index)
    bond = c._required_bond(ag_of(c, agreement_id))
    return json.loads(pay_as(by, c, "appeal", bond, agreement_id, index))


DRAND_HASH = "8990e7a9aaed2ffed73dbd7092123d6f289930540d7651336225dc172e51b2ce"
DRAND_HOSTS = ("api.drand.sh", "api2.drand.sh", "api3.drand.sh", "drand.cloudflare.com")


def drand_pages(round_no, seed="beacon", relays=DRAND_HOSTS, round_override=None, bad_randomness=False,
                info=None):
    """Mocked drand relay responses for one round, signed with a fake but
    well-formed 96-byte signature whose sha256 is the randomness."""
    sig = (hashlib.sha256(seed.encode()).hexdigest() * 3)[:192]
    prev = (hashlib.sha256((seed + "p").encode()).hexdigest() * 3)[:192]
    rnd = hashlib.sha256(bytes.fromhex(sig)).hexdigest()
    if bad_randomness:
        rnd = "ab" * 32
    record = json.dumps({"round": round_override or round_no, "randomness": rnd, "signature": sig,
                         "previous_signature": prev})
    chain_info = json.dumps(info or {"hash": DRAND_HASH, "period": 30, "genesis_time": 1595431050,
                                     "public_key": "00" * 48, "schemeID": "pedersen-bls-chained"})
    pages = {}
    for host in relays:
        pages[f"https://{host}/{DRAND_HASH}/info"] = chain_info
        pages[f"https://{host}/{DRAND_HASH}/public/{round_no}"] = record
    return pages


def draw(c, agreement_id, index, beacon="beacon", **kw):
    inst = inst_of(c, agreement_id, index)
    deadline = int((M.InstallPact._parse_iso(inst["appeal_deadline"]) - T0).total_seconds())
    set_now(deadline + 120)
    with explorer(drand_pages(inst["appeal"]["draw_round"], seed=beacon, **kw)):
        as_(STRANGER, c, "draw_jury", agreement_id, index)
    return inst_of(c, agreement_id, index)["jury"]["selected_jurors"]


def vote_all(c, agreement_id, index, votes, salt="s", skip_reveal=()):
    """`votes` maps a juror address to a ruling (or None to skip revealing).
    Commits all, moves past the commit window, reveals."""
    jury = inst_of(c, agreement_id, index)["jury"]
    for juror in jury["selected_jurors"]:
        vote = votes.get(juror, votes.get("*"))
        if vote is not None:
            as_(juror, c, "commit_vote", agreement_id, index, commit_hash(vote, salt, juror, agreement_id, index))
    commit_deadline = int((M.InstallPact._parse_iso(jury["commit_deadline"]) - T0).total_seconds())
    set_now(commit_deadline + 1)
    for juror in jury["selected_jurors"]:
        vote = votes.get(juror, votes.get("*"))
        if vote is not None and juror not in skip_reveal:
            as_(juror, c, "reveal_vote", agreement_id, index, vote, salt)
    reveal_deadline = int((M.InstallPact._parse_iso(jury["reveal_deadline"]) - T0).total_seconds())
    set_now(reveal_deadline + 1)
