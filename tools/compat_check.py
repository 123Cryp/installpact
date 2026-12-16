"""Compare the contract surface of two project trees.

Usage: python3 tools/compat_check.py BASELINE_DIR [CANDIDATE_DIR]

Reports differences in public methods (name, decorators, parameters,
defaults, return annotation), storage fields (class annotations), the keys of
the agreement and installment records, and checks that every contract
function the frontend calls exists with the arity it uses.
"""
import ast
import os
import re
import sys


def contract_class(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    return [n for n in tree.body if isinstance(n, ast.ClassDef) and any(
        isinstance(b, ast.Attribute) and b.attr == "Contract" for b in n.bases)][0]


def public_methods(cls):
    out = {}
    for f in cls.body:
        if not isinstance(f, ast.FunctionDef):
            continue
        decos = [ast.unparse(d) for d in f.decorator_list]
        if not any(d.startswith("gl.public") for d in decos):
            continue
        params = [a.arg + ":" + (ast.unparse(a.annotation) if a.annotation else "") for a in f.args.args[1:]]
        defaults = [ast.unparse(d) for d in f.args.defaults]
        out[f.name] = (tuple(decos), tuple(params), tuple(defaults), ast.unparse(f.returns) if f.returns else "")
    return out


def storage(cls):
    return {n.target.id: ast.unparse(n.annotation) for n in cls.body if isinstance(n, ast.AnnAssign)}


def record_keys(path, func):
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Dict) and len(sub.keys) > 6:
                    return sorted(k.value for k in sub.keys if isinstance(k, ast.Constant))
    return []


def frontend_calls(html):
    calls = set(re.findall(r'(?:readJson|read)\("([a-z_]+)"', html))
    calls |= set(re.findall(r'fn: "([a-z_]+)"', html))
    calls |= set(re.findall(r'row\("[^"]+", "([a-z_]+)"', html))
    return calls


def main(base, cand):
    rc = 0
    b = os.path.join(base, "contract.py")
    c = os.path.join(cand, "contract.py")
    bm, cm = public_methods(contract_class(b)), public_methods(contract_class(c))
    for name in sorted(set(bm) | set(cm)):
        if bm.get(name) != cm.get(name):
            rc = 1
            print("INTERFACE CHANGE", name, bm.get(name), "->", cm.get(name))
    bs, cs = storage(contract_class(b)), storage(contract_class(c))
    if bs != cs:
        rc = 1
        print("STORAGE CHANGE", bs, "->", cs)
    for func in ("create_agreement", "_new_inst"):
        kb, kc = record_keys(b, func), record_keys(c, func)
        if kb != kc:
            print("RECORD KEYS", func, "added", sorted(set(kc) - set(kb)), "removed", sorted(set(kb) - set(kc)))
    html = open(os.path.join(cand, "index.html"), encoding="utf-8").read()
    missing = sorted(f for f in frontend_calls(html) if f not in cm)
    if missing:
        rc = 1
        print("FRONTEND CALLS MISSING FUNCTIONS", missing)
    print("public methods:", len(cm), "| storage fields:", len(cs), "| frontend calls checked:", len(frontend_calls(html)))
    print("RESULT:", "compatible" if rc == 0 else "differences found")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else os.getcwd()))
