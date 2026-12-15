"""Tests del wizard Processar contra llistes de notes obsoletes.

Regressió: en re-processar un lot sense recarregar la llista, els Path
cachejats apunten a fitxers ~ ja renombrats (~ -> + / *) i petaven amb
FileNotFoundError ([Errno 2]). Verifiquem les dues defenses:
  1. _go_back recarrega la llista en tornar a la pàgina 0.
  2. _process_next omet (no peta) una nota el path de la qual ja no existeix.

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


@unittest.skipUnless(_HAS_QT, "PySide6 no disponible")
class TestWizardProcessarStale(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_wizard(self, corrected_notes):
        from gui.wizard_processar import WizardProcessar, _BatchItem
        obsidian = MagicMock()
        obsidian.find_corrected_notes.return_value = corrected_notes
        calendar = MagicMock()
        wizard = WizardProcessar(calendar, obsidian)
        return wizard, obsidian, _BatchItem

    def test_process_next_skips_missing_note(self):
        # Una nota amb un path inexistent (renombrada en una passada anterior)
        # s'ha d'ometre, no fer petar el lot.
        wizard, obsidian, _BatchItem = self._make_wizard([])
        missing = Path("/no/existeix/260623_x~.md")
        wizard.batch_results = {0: _BatchItem(note={'path': missing,
                                                     'title': 'x', 'date': '260623'},
                                              option='Resum+ordre dia')}
        wizard._batch_queue = [0]
        wizard._batch_done_count = 0
        wizard.progress_batch.setRange(0, 1)

        wizard._process_next()

        self.assertEqual(wizard.batch_results[0].status, 'skipped')
        # No s'ha intentat llegir la transcripció del fitxer inexistent.
        obsidian.read_transcript.assert_not_called()

    def test_go_back_disconnects_running_worker(self):
        # Un worker en curs no es pot aturar (QThread dins de run()); en tornar
        # enrere cal desconnectar-ne els senyals perquè el resultat tardà no
        # escrigui al vault ni marqui files d'un lot posterior.
        wizard, _obsidian, _ = self._make_wizard([])
        worker = MagicMock()
        worker.isRunning.return_value = True
        wizard.worker_processing = worker
        wizard._batch_queue = [0, 1]
        wizard.stack.setCurrentIndex(1)

        from PySide6.QtWidgets import QMessageBox
        with patch.object(QMessageBox, 'question',
                          return_value=QMessageBox.StandardButton.Yes):
            wizard._go_back()

        worker.finished.disconnect.assert_called_once()
        worker.error.disconnect.assert_called_once()
        self.assertIsNone(wizard.worker_processing)
        self.assertEqual(wizard._batch_queue, [])
        self.assertEqual(wizard.stack.currentIndex(), 0)

    def test_confirm_close_keeps_worker_when_user_says_no(self):
        # Respondre "No" al diàleg de tancament ha de deixar el batch intacte.
        wizard, _obsidian, _ = self._make_wizard([])
        worker = MagicMock()
        worker.isRunning.return_value = True
        wizard.worker_processing = worker
        wizard._batch_queue = [0]

        from PySide6.QtWidgets import QMessageBox
        with patch.object(QMessageBox, 'question',
                          return_value=QMessageBox.StandardButton.No):
            self.assertFalse(wizard._confirm_close())

        worker.finished.disconnect.assert_not_called()
        self.assertIs(wizard.worker_processing, worker)
        self.assertEqual(wizard._batch_queue, [0])

    def test_confirm_close_releases_worker_when_user_says_yes(self):
        wizard, _obsidian, _ = self._make_wizard([])
        worker = MagicMock()
        worker.isRunning.return_value = True
        wizard.worker_processing = worker
        wizard._batch_queue = [0]

        from PySide6.QtWidgets import QMessageBox
        with patch.object(QMessageBox, 'question',
                          return_value=QMessageBox.StandardButton.Yes):
            self.assertTrue(wizard._confirm_close())

        worker.finished.disconnect.assert_called_once()
        worker.setParent.assert_called_once_with(None)
        self.assertIsNone(wizard.worker_processing)
        self.assertEqual(wizard._batch_queue, [])

    # -- Regressió 2026-11-26: doble processat concurrent de la mateixa nota --
    # El botó "Tancar" quedava actiu mentre el lot corria (_update_nav es
    # cridava abans d'engegar el worker) i accept() no passava per
    # _confirm_close: el wizard es tancava amb el worker viu i connectat,
    # l'usuari reobria i reprocessava la mateixa nota; la segona passada
    # sobreescrivia l'Ordre del dia i petava en reanomenar ~ -> + (Errno 2).

    def _start_batch_with_fake_worker(self, wizard):
        """Engega un lot d'una nota amb el worker substituït per un mock viu."""
        from PySide6.QtWidgets import QTableWidgetItem  # noqa: F401
        worker = MagicMock()
        worker.isRunning.return_value = True

        def fake_start_seguiment(idx, note, transcript, brief):
            wizard.worker_processing = worker

        wizard.notes = [{'path': Path(__file__), 'title': 'x', 'date': '261126'}]
        wizard.row_combos = {0: MagicMock(currentText=MagicMock(return_value='Resum+ordre dia'))}
        with patch.object(wizard, '_batch_start_seguiment', side_effect=fake_start_seguiment):
            wizard.stack.setCurrentIndex(1)
            wizard._update_nav()
            wizard._prepare_and_start_batch([0])
        return worker

    def test_close_button_disabled_while_batch_running(self):
        wizard, _obsidian, _ = self._make_wizard([])
        self._start_batch_with_fake_worker(wizard)
        self.assertFalse(wizard.btn_next.isEnabled())

    def test_close_button_enabled_when_batch_done(self):
        wizard, _obsidian, _ = self._make_wizard([])
        worker = self._start_batch_with_fake_worker(wizard)
        # En acabar l'últim item, el senyal pot arribar abans que run() retorni
        # (isRunning encara True): el botó s'ha d'activar igualment.
        wizard._batch_mark_done(0)
        wizard._process_next()
        self.assertTrue(worker.isRunning())
        self.assertTrue(wizard.btn_next.isEnabled())

    def test_accept_goes_through_confirm_close(self):
        wizard, _obsidian, _ = self._make_wizard([])
        worker = MagicMock()
        worker.isRunning.return_value = True
        wizard.worker_processing = worker
        wizard._batch_queue = [0]

        from PySide6.QtWidgets import QMessageBox
        with patch.object(QMessageBox, 'question',
                          return_value=QMessageBox.StandardButton.No):
            wizard.accept()

        from PySide6.QtWidgets import QDialog
        self.assertNotEqual(wizard.result(), QDialog.DialogCode.Accepted)
        self.assertIs(wizard.worker_processing, worker)
        worker.finished.disconnect.assert_not_called()

    def _item_with_missing_note(self, wizard, _BatchItem):
        missing = Path("/no/existeix/261126_x~.md")
        wizard.batch_results = {0: _BatchItem(note={'path': missing,
                                                     'title': 'x', 'date': '261126'},
                                              option='Resum+ordre dia')}
        wizard._batch_queue = []
        wizard._batch_done_count = 0
        wizard.progress_batch.setRange(0, 1)
        wizard.table_batch.setRowCount(1)

    def test_seguiment_finished_skips_when_note_already_processed(self):
        # Si la nota ~ ja no hi és (una altra passada l'ha marcada +), no es
        # pot sobreescriure l'Ordre del dia (potser ja editat per l'usuari).
        wizard, obsidian, _BatchItem = self._make_wizard([])
        self._item_with_missing_note(wizard, _BatchItem)
        with patch('meeting_analyzer.format_ordre_del_dia') as fmt:
            wizard._batch_on_seguiment_finished(0, MagicMock())
            fmt.assert_not_called()
        self.assertEqual(wizard.batch_results[0].status, 'skipped')
        obsidian.ordre_del_dia_path.assert_not_called()
        obsidian.mark_as_ordre_generated.assert_not_called()

    def test_resum_finished_skips_when_note_already_processed(self):
        wizard, obsidian, _BatchItem = self._make_wizard([])
        self._item_with_missing_note(wizard, _BatchItem)
        wizard._batch_on_resum_finished(0, MagicMock())
        self.assertEqual(wizard.batch_results[0].status, 'skipped')
        obsidian.ordre_del_dia_path.assert_not_called()
        obsidian.mark_as_ordre_generated.assert_not_called()

    def test_daily_finished_skips_when_note_already_processed(self):
        # Sincro: sense la defensa es duplicaria el bloc a l'anual.
        wizard, obsidian, _BatchItem = self._make_wizard([])
        self._item_with_missing_note(wizard, _BatchItem)
        wizard._batch_on_daily_finished(0, MagicMock(), "# t\ncos")
        self.assertEqual(wizard.batch_results[0].status, 'skipped')
        obsidian.append_to_year_note.assert_not_called()
        obsidian.mark_as_processed.assert_not_called()

    def test_go_back_reloads_notes(self):
        # En tornar a la pàgina 0, la llista es refresca (descarta paths obsolets).
        stale = [{'path': Path("/v/Reunions/Seguiment/A/Reunions/260601_a~.md"),
                  'title': 'a', 'date': '260601'}]
        wizard, obsidian, _ = self._make_wizard(stale)
        self.assertEqual(len(wizard.notes), 1)

        # Simula que el lot ja s'ha processat: la nova càrrega retorna llista buida.
        obsidian.find_corrected_notes.return_value = []
        wizard.stack.setCurrentIndex(1)
        wizard.worker_processing = None

        wizard._go_back()

        self.assertEqual(wizard.stack.currentIndex(), 0)
        self.assertEqual(wizard.notes, [])
        self.assertGreaterEqual(obsidian.find_corrected_notes.call_count, 2)


if __name__ == "__main__":
    unittest.main()
