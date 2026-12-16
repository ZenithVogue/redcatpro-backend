import ast
import unittest
from pathlib import Path


tree = ast.parse((Path(__file__).parent / "main.py").read_text(encoding="utf-8"))
names = {"SCRIPT_STYLES", "CATEGORY_GUIDANCE", "_duration_seconds", "_category_guidance", "_resolve_script_style", "_style_metadata"}
selected = [node for node in tree.body if isinstance(node, (ast.Assign, ast.FunctionDef)) and
            (any(isinstance(target, ast.Name) and target.id in names for target in node.targets)
             if isinstance(node, ast.Assign) else node.name in names)]
namespace = {"math": __import__("math")}
exec(compile(ast.Module(body=selected, type_ignores=[]), "main.py", "exec"), namespace)


class ScriptStyleTests(unittest.TestCase):
    def test_exactly_five_supported_styles(self):
        self.assertEqual(
            set(namespace["SCRIPT_STYLES"]),
            {"professional", "humorous", "examples", "formal"},
        )
        for style_id in namespace["SCRIPT_STYLES"]:
            self.assertEqual(namespace["_resolve_script_style"](style_id, "business", "60s"), style_id)

    def test_auto_resolves_by_category_and_duration(self):
        resolve = namespace["_resolve_script_style"]
        self.assertEqual(resolve("auto", "story", "60s"), "professional")
        self.assertEqual(resolve("auto", "business", "60s"), "professional")
        self.assertEqual(resolve("auto", "motivation", "60s"), "humorous")
        self.assertEqual(resolve("auto", "motivation", "3m"), "examples")
        self.assertEqual(resolve("auto", "other", "60s"), "formal")
        self.assertEqual(resolve("auto", "other", "3m"), "professional")

    def test_unknown_style_falls_back_to_professional(self):
        self.assertEqual(namespace["_resolve_script_style"]("not-a-style", "story", "60s"), "professional")

    def test_category_guidance_has_general_fallback(self):
        self.assertIn("ရောဂါရှာဖွေခြင်း", namespace["_category_guidance"]("health")["avoid"])
        self.assertIn("အသုံးဝင်", namespace["_category_guidance"]("custom category")["tone"])


if __name__ == "__main__":
    unittest.main()
