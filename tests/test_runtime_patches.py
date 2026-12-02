import html
import json
import os
from pathlib import Path
import re
import unittest

from src.runtime_patches import select_runtime_patches, uses_pregnancy_records

ROOT = Path(__file__).resolve().parents[1]
BOOT = ROOT / "mods/FertilityExpansion/boot.json"


def passages(path):
    text = path.read_text(encoding="utf-8")
    return {html.unescape(name): html.unescape(body) for name, body in re.findall(
        r'<tw-passagedata\b[^>]*\bname="([^"]+)"[^>]*>([\s\S]*?)</tw-passagedata>', text
    )}


class RuntimePassageTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("DOL_GAME_SOURCE"), "Set DOL_GAME_SOURCE to check an upstream game tree")
    def test_selected_rules_match_upstream_source_tree(self):
        tree = Path(os.environ["DOL_GAME_SOURCE"])
        version = re.search(r'\bversion:\s*"([^"]+)"', (tree / "01-config/sugarcubeConfig.js").read_text())[1]
        rules = select_runtime_patches(json.loads(BOOT.read_text()), version)["addonPlugin"][0]["params"]
        wanted = {rule["passage"] for rule in rules}
        native = {}
        for file in tree.rglob("*.twee"):
            parts = re.split(r"^:: ([^\n]+)\n", file.read_text(), flags=re.MULTILINE)
            for title, body in zip(parts[1::2], parts[2::2]):
                name = re.split(r"\s+[\[{]", title, maxsplit=1)[0].strip()
                if name in wanted:
                    native[name] = body
        for rule in rules:
            with self.subTest(version=version, passage=rule["passage"]):
                count = native[rule["passage"]].count(rule["findString"])
                if rule.get("all"):
                    orgasm = native[rule["passage"]].split('<<widget "gwylanRitualOrgasm">>', 1)[1].split("<</widget>>", 1)[0]
                    self.assertGreater(count, 1)
                    self.assertEqual(count, orgasm.count(rule["findString"]))
                else:
                    self.assertEqual(count, 1)

    def test_selects_variants_without_mutating_source_or_shipping_build_metadata(self):
        source = json.loads(BOOT.read_text(encoding="utf-8"))
        before = json.dumps(source, ensure_ascii=False)
        old = select_runtime_patches(source, "0.5.11.9")
        new = select_runtime_patches(source, "0.5.12.13")
        self.assertEqual(9, len(old["addonPlugin"][0]["params"]))
        self.assertEqual(14, len(new["addonPlugin"][0]["params"]))
        self.assertNotIn("edenRecords", json.dumps(old))
        self.assertNotIn("edenRecords", json.dumps(new))
        self.assertEqual(before, json.dumps(source, ensure_ascii=False))
        self.assertFalse(uses_pregnancy_records("0.5.11.9"))
        self.assertTrue(uses_pregnancy_records("0.5.12.13"))
        with self.assertRaises(ValueError):
            uses_pregnancy_records("invalid")

    def test_all_selected_anchors_match_actual_html_once_in_both_versions(self):
        source = json.loads(BOOT.read_text(encoding="utf-8"))
        default_roots = {
            "0.5.11.9": ROOT.parent / "DoL-0.5.11.9-Lyra-1.0.0a-goose-0815/Degrees of Lewdity.html",
            "0.5.12.13": ROOT.parent / "DoL-0.5.12.13-Lyra-1.0.1a-goose-1004.1/Degrees of Lewdity.html",
        }
        for version, default in default_roots.items():
            runtime = Path(os.environ.get("DOL_0512_HTML" if version == "0.5.12.13" else "DOL_0511_HTML", default))
            if not runtime.exists():
                self.skipTest(f"Native HTML unavailable for {version}")
            native = passages(runtime)
            compiled = select_runtime_patches(source, version)
            for rule in compiled["addonPlugin"][0]["params"]:
                with self.subTest(version=version, passage=rule["passage"]):
                    body = native[rule["passage"]]
                    matches = body.count(rule["findString"])
                    if rule.get("all"):
                        orgasm = body.split('<<widget "gwylanRitualOrgasm">>', 1)[1].split("<</widget>>", 1)[0]
                        self.assertGreater(matches, 1)
                        self.assertEqual(matches, orgasm.count(rule["findString"]))
                    else:
                        self.assertEqual(1, matches)
                    patched = body.replace(rule["findString"], rule["replace"], matches)
                    self.assertNotEqual(patched, native[rule["passage"]])
                    self.assertIn(rule["replace"], patched)
                    if rule["passage"] == "Widgets Effects Man":
                        action = patched.split('<<if $penisaction is "forceImpregnation">>', 1)[1]
                        tattoo, success = action.split("<</if>>", 1)[0].split("<<else>>")
                        self.assertIn('is "Gwylan" and !window.EdenPregnancySettings?.allowsGwylanPregnancy()', tattoo)
                        self.assertIn("Gwylan's tattoo sparks.", tattoo)
                        self.assertIn("<<set _npcForceImpregnation to true>>", success)
                    if rule["passage"] == "Gwylan Widgets":
                        init = patched.split('<<widget "gwylanCombatInit">>', 1)[1].split("<</widget>>", 1)[0]
                        self.assertNotIn("wantsPregnancy", init)
                        self.assertIn("allowsGwylanPregnancy()", init)
                        self.assertEqual(1, init.count("<<set $disableImpregnation to true>>"))
                        self.assertEqual(1, init.count("<<set $disableNormalImpregnation to true>>"))
                    if uses_pregnancy_records(version):
                        self.assertNotIn("$children", rule["replace"])
                        self.assertNotIn("recordSperm", rule["replace"])
                        self.assertNotIn("pregnancyGenerator", rule["replace"])
            if uses_pregnancy_records(version):
                self.assertFalse(any(p["passage"] == "Widgets Orgasm" for p in compiled["addonPlugin"][0]["params"]))
                for genital, widget in [("hand", "takeHandholdingVirginity"), ("kiss", "takeKissVirginity")]:
                    rule = next(p for p in compiled["addonPlugin"][0]["params"] if p["passage"] == "Widgets Combat" and f'"{genital}"' in p["replace"])
                    body = native["Widgets Combat"]
                    start = body.index(f'<<widget "{widget}">>')
                    end = body.index("<</widget>>", start)
                    self.assertIn(rule["findString"], body[start:end])

    def test_remaining_interaction_pages_query_the_current_child_layer(self):
        for name in ["eden-interactions", "eden-bed-visit", "eden-encounter-dialogue"]:
            with self.subTest(page=name):
                content = (ROOT / f"mods/FertilityExpansion/game/{name}.twee").read_text(encoding="utf-8")
                self.assertNotIn("$children", content)
                self.assertIn("window.EdenChildData", content)


if __name__ == "__main__":
    unittest.main()
