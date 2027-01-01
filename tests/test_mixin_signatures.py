#!/usr/bin/env python3
"""Regresi bug restruktur v0.08 (Arthur 2027-01-01, Mac render part1).

langit_layers/terrain_layers kehilangan @staticmethod dan lima
method cls kehilangan @classmethod saat monolit dipecah jadi
package renderer, sehingga self.langit_layers(sc) melempar
TypeError di _validate sebelum render mulai. Unit test lama tidak
menangkapnya karena jalur itu hanya kena render project nyata.

Test ini mengaudit SEMUA method di app/ (service/util/dkk): method
tanpa self/cls wajib @staticmethod, method ber-cls wajib
@classmethod. Plus memanggil ketujuh method yang pernah rusak
lewat class Renderer persis seperti pemanggilan self. di core.
Jalankan: ./test.sh
"""
import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.service.facade import Renderer  # noqa: E402


class MixinSignatureTest(unittest.TestCase):
    def test_semua_method_mixin_signature_cocok(self):
        rusak = []
        for path in sorted((ROOT / "app").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                for fn in node.body:
                    if not isinstance(fn, ast.FunctionDef):
                        continue
                    args = [a.arg for a in fn.args.args]
                    dec = {ast.unparse(d) for d in fn.decorator_list}
                    if "staticmethod" in dec or "classmethod" in dec:
                        continue
                    if not args or args[0] not in ("self", "cls"):
                        rusak.append(
                            f"{path.name}:{fn.lineno} {node.name}."
                            f"{fn.name}{tuple(args)} tanpa "
                            "@staticmethod")
                    elif args[0] == "cls":
                        rusak.append(
                            f"{path.name}:{fn.lineno} {node.name}."
                            f"{fn.name} ber-cls tanpa @classmethod")
        self.assertEqual(rusak, [])

    def test_method_yang_pernah_rusak_bisa_dipanggil(self):
        sc = {"langit": {"belakang": {"file": "assets/sky/a.png"}},
              "celestial_bodies": [{"file": "bulan"}],
              "terrain": {"file": "assets/terrain/t.png"}}
        self.assertEqual(Renderer.langit_layers(sc)[0][0], "belakang")
        self.assertEqual(Renderer.langit_layer(sc)["file"],
                         "assets/sky/a.png")
        self.assertEqual(Renderer.terrain_layers(sc)[0][0], "belakang")
        self.assertEqual(Renderer.benda_langit_list(sc)[0]["file"],
                         "assets/sky/bulan.png")
        self.assertEqual(Renderer.efek_cahaya_list(sc, []), [])
        self.assertEqual(Renderer._norm_benda("bulan")["file"],
                         "assets/sky/bulan.png")
        self.assertEqual(
            Renderer.sky_name_parts("langit_malam_01.png"),
            ("langit", "malam", "01"))


if __name__ == "__main__":
    unittest.main()
