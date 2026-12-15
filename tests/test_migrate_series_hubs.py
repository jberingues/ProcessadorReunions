"""Tests de scripts/migrate_series_hubs.py (migració one-shot).

Executar amb: uv run python -m unittest discover -s tests
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from migrate_series_hubs import find_series, migrate


class TestMigrateSeriesHubs(unittest.TestCase):
    def setUp(self):
        self.vault = Path(tempfile.mkdtemp())
        self.reunions = self.vault / "Reunions"

    def tearDown(self):
        shutil.rmtree(self.vault)

    def _serie(self, rel, *subs):
        d = self.reunions / rel
        d.mkdir(parents=True)
        for s in subs:
            (d / s).mkdir()
        return d

    def _hub(self, d):
        return d / f"{d.name}.md"

    def test_creates_missing_hub_with_tipus(self):
        joan = self._serie("Persones/Joan", "Reunions")
        celo = self._serie("Proveïdors/CELO", "Correus")
        migrate(self.vault, apply=True, log=lambda *_: None)
        self.assertIn("tipus: persona", self._hub(joan).read_text(encoding="utf-8"))
        text = self._hub(celo).read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\ntype: hub\ntipus: proveïdor\n"))
        self.assertIn("# CELO", text)

    def test_fills_empty_hub(self):
        d = self._serie("Proveïdors/DNAKE", "Reunions")
        self._hub(d).write_text("", encoding="utf-8")
        migrate(self.vault, apply=True, log=lambda *_: None)
        self.assertIn("## Resum", self._hub(d).read_text(encoding="utf-8"))

    def test_prepends_frontmatter_keeping_content(self):
        d = self._serie("Proveïdors/AVNET", "Reunions")
        self._hub(d).write_text("# AVNET\n\n## reunió antiga\n- punt\n", encoding="utf-8")
        migrate(self.vault, apply=True, log=lambda *_: None)
        text = self._hub(d).read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\ntype: hub\ntipus: proveïdor\naliases: []\n---\n"))
        self.assertIn("# AVNET\n\n## reunió antiga\n- punt\n", text)
        self.assertNotIn("## Resum", text)

    def test_hub_with_frontmatter_untouched(self):
        d = self._serie("Persones/Joan", "Reunions")
        original = "---\ntype: hub\ntipus: persona\naliases: [Joanet]\n---\n# Joan\n"
        self._hub(d).write_text(original, encoding="utf-8")
        counts = migrate(self.vault, apply=True, log=lambda *_: None)
        self.assertEqual(self._hub(d).read_text(encoding="utf-8"), original)
        self.assertEqual(counts["ok"], 1)

    def test_dry_run_writes_nothing(self):
        d = self._serie("Persones/Joan", "Reunions")
        counts = migrate(self.vault, apply=False, log=lambda *_: None)
        self.assertFalse(self._hub(d).exists())
        self.assertEqual(counts["created"], 1)

    def test_idempotent(self):
        self._serie("Persones/Joan", "Reunions")
        migrate(self.vault, apply=True, log=lambda *_: None)
        counts = migrate(self.vault, apply=True, log=lambda *_: None)
        self.assertEqual(counts["created"] + counts["filled"] + counts["prepended"], 0)

    def test_nested_series_and_structural_subfolders(self):
        self._serie("Proveïdors/ERNI", "Reunions", "Fitxers")
        self._serie("Proveïdors/ERNI/Treball BLE", "Reunions")
        self._serie("Proveïdors/ERNI/Notes")  # sense Reunions/Correus → no és sèrie
        names = [d.name for d, _ in find_series(self.vault)[0]]
        self.assertEqual(names, ["ERNI", "Treball BLE"])

    def test_skips_templates_and_other_top_levels(self):
        self._serie("Proveïdors/xProveïdor", "Reunions")
        self._serie("Persones/xSeguiment", "Reunions")
        self._serie("Projectes/A10Pro", "Reunions")
        self._serie("Clients/ACME", "Correus")
        self.assertEqual(find_series(self.vault)[0], [])

    def test_duplicate_leaf_names_skipped(self):
        a = self._serie("Proveïdors/ARROW", "Reunions")
        m1 = self._serie("Proveïdors/ARROW/Microchip", "Reunions")
        m2 = self._serie("Proveïdors/Microchip", "Reunions")
        series, duplicates = find_series(self.vault)
        self.assertEqual([d for d, _ in series], [a])
        self.assertEqual(duplicates, {"Microchip": [m1, m2]})
        migrate(self.vault, apply=True, log=lambda *_: None)
        self.assertFalse(self._hub(m1).exists())
        self.assertFalse(self._hub(m2).exists())


if __name__ == "__main__":
    unittest.main()
