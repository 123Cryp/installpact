import ast
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEPLOY = os.path.join(ROOT, "contract_deploy.py")
SOURCE = os.path.join(ROOT, "contract.py")
HEADER = '# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }'


def lines():
    with open(DEPLOY, encoding="utf-8") as fh:
        return fh.read().split("\n")


class TestDeployFile(unittest.TestCase):
    def test_exactly_two_header_lines_come_first(self):
        head = lines()
        self.assertEqual(head[0], "# v0.2.16")
        self.assertEqual(head[1], HEADER)

    def test_no_other_comment_lines(self):
        for n, line in enumerate(lines()[2:], 3):
            self.assertFalse(line.lstrip().startswith("#"), f"line {n}")

    def test_no_docstrings(self):
        tree = ast.parse("\n".join(lines()))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                body = node.body
                if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                        and isinstance(body[0].value.value, str):
                    self.fail(f"docstring in {getattr(node, 'name', 'module')}")

    def test_matches_the_build_script(self):
        done = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_deploy.py"), "--check"],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_same_public_surface_as_the_source(self):
        def surface(path):
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "InstallPact"][0]
            return sorted(f.name for f in cls.body if isinstance(f, ast.FunctionDef) and not f.name.startswith("_"))
        self.assertEqual(surface(DEPLOY), surface(SOURCE))

    def test_single_contract_class(self):
        with open(DEPLOY, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        contracts = [n for n in tree.body if isinstance(n, ast.ClassDef) and any(
            isinstance(b, ast.Attribute) and b.attr == "Contract" for b in n.bases)]
        self.assertEqual(len(contracts), 1)

    def test_no_non_ascii_text(self):
        with open(DEPLOY, encoding="utf-8") as fh:
            fh.read().encode("ascii")

    def test_source_has_no_persian_or_arabic(self):
        with open(SOURCE, encoding="utf-8") as fh:
            for ch in fh.read():
                self.assertFalse(0x600 <= ord(ch) <= 0x6FF, "non-English letters in contract.py")


if __name__ == "__main__":
    unittest.main()
