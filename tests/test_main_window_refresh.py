"""Test del botó Refrescar del tauler principal.

Si s'esborra o es reanomena una nota fora de l'app (Obsidian, Finder), el
tauler no se n'assabenta fins que tanca un wizard. El botó Refrescar
re-escaneja el vault a demanda.

Executar amb: uv run python -m unittest discover -s tests
"""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "gui"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
    _HAS_QT = True
except Exception:  # pragma: no cover - entorn sense Qt
    _HAS_QT = False


def _note(name, date):
    return {'path': Path(f"/v/Reunions/Persones/A/Reunions/{name}"), 'date': date, 'title': name}


@unittest.skipUnless(_HAS_QT, "PySide6 no disponible")
class TestMainWindowRefresh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_refrescar_torna_a_escanejar_el_vault(self):
        import gui.main_window as mw
        obsidian = MagicMock()
        obsidian.find_uncorrected_notes.return_value = [_note('260601_a.md', '260601'),
                                                        _note('260602_b.md', '260602')]
        obsidian.find_corrected_notes.return_value = []
        obsidian.find_pending_consolidation_notes.return_value = []

        with patch.object(mw, 'CalendarMatcher'), patch.object(mw, 'GmailFetcher'), \
                patch.object(mw, 'PlaudClient'), patch.object(mw, 'ObsidianWriter', return_value=obsidian):
            window = mw.MainWindow('/v')

        self.assertEqual(window.list_correccio.count(), 2)

        # Una nota s'esborra fora de l'app
        obsidian.find_uncorrected_notes.return_value = [_note('260601_a.md', '260601')]
        window.btn_refrescar.click()

        self.assertEqual(window.list_correccio.count(), 1)
        self.assertEqual(window.box_correccio.title(), "Per corregir (1)")


if __name__ == '__main__':
    unittest.main()
