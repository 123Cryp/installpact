"""Builds contract_deploy.py from contract.py.

contract_deploy.py is what gets uploaded to GenLayer Studio. It holds only the
two header lines and then code: every comment and docstring is removed with
the Python AST (never with regular expressions). Comments disappear because
the code is regenerated from the syntax tree; docstrings are dropped by
deleting the leading string-expression statement of each module, class and
function body.

Usage: python3 tools/build_deploy.py [--check]
  --check  exit 1 if contract_deploy.py is not exactly what would be built.
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "contract.py")
TARGET = os.path.join(ROOT, "contract_deploy.py")
VERSION_LINE = "# v0.2.16"
DEPENDS_LINE = '# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }'


def _is_docstring(node):
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


class _StripDocstrings(ast.NodeTransformer):
    def _strip(self, node):
        self.generic_visit(node)
        if node.body and _is_docstring(node.body[0]):
            node.body = node.body[1:] or [ast.Pass()]
        return node

    visit_Module = _strip
    visit_ClassDef = _strip
    visit_FunctionDef = _strip
    visit_AsyncFunctionDef = _strip


def build(source_text):
    tree = _StripDocstrings().visit(ast.parse(source_text))
    ast.fix_missing_locations(tree)
    body = ast.unparse(tree)
    compile(body, "contract_deploy.py", "exec")
    return VERSION_LINE + "\n" + DEPENDS_LINE + "\n" + body + "\n"


def main():
    with open(SOURCE, encoding="utf-8") as fh:
        text = build(fh.read())
    if "--check" in sys.argv:
        with open(TARGET, encoding="utf-8") as fh:
            sys.exit(0 if fh.read() == text else 1)
    with open(TARGET, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"wrote {TARGET} ({len(text)} bytes, {text.count(chr(10))} lines)")


if __name__ == "__main__":
    main()
