"""Förloppet: rapporter, Avbryt och fönstret som visar dem."""
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qgis.testing import start_app

app = start_app()

from qgis.PyQt.QtWidgets import QApplication
from rita_detaljplan.core import progress
from rita_detaljplan.gui import progress_window
from rita_detaljplan.gui.progress_window import busy


class Watcher:
    def __init__(self, cancel_at=None):
        self.seen, self.cancel_at = [], cancel_at

    def show(self, heading, text, share, now, locked):
        self.seen.append((heading, text, share, locked))

    def wants_to_cancel(self):
        return self.cancel_at is not None and len(self.seen) >= self.cancel_at


class ReportTests(unittest.TestCase):
    def test_nothing_happens_when_nobody_listens(self):
        progress.report("Läser", 1, 2)

    def test_the_share_covers_all_plans_when_there_are_several(self):
        with progress.listen(Watcher()) as watcher:
            progress.report("Läser", 1, 4)
            with progress.part("Exporterar b", 1, 2):
                progress.report("Läser", 1, 2)
        self.assertEqual(watcher.seen, [("", "Läser", 0.25, False), ("Exporterar b (2 av 2)", "", 0.5, False),
                                        ("Exporterar b (2 av 2)", "Läser", 0.75, False)])

    def test_cancelling_stops_at_the_next_report_but_never_inside_a_locked_part(self):
        with progress.listen(Watcher(cancel_at=1)) as watcher:
            with progress.locked():
                progress.report("Byter plats på lagren")
                progress.report("Byter plats på lagren")
            with self.assertRaises(progress.Cancelled):
                progress.report("Läser")
        self.assertEqual(len(watcher.seen), 2)

    def test_another_thread_never_touches_the_window(self):
        with progress.listen(Watcher()) as watcher:
            thread = threading.Thread(target=progress.report, args=("Läser",))
            thread.start()
            thread.join()
        self.assertEqual(watcher.seen, [])


class WindowTests(unittest.TestCase):
    def window(self):
        return next((w for w in QApplication.topLevelWidgets()
                     if isinstance(w, progress_window.ProgressWindow) and w.isVisible()), None)

    def test_a_short_step_shows_only_the_wait_cursor(self):
        with busy(None, "Exporterar"):
            progress.report("Läser", 1, 2)
            self.assertIsNone(self.window())
            self.assertIsNotNone(QApplication.overrideCursor())
        self.assertIsNone(QApplication.overrideCursor())

    def test_a_long_step_shows_the_text_and_the_bar_and_goes_away(self):
        with mock.patch.object(progress_window, "DELAY", 0), busy(None, "Exporterar", cancellable=True):
            progress.report("Läser egenskaper", 1, 4)
            window = self.window()
            self.assertEqual(window.text.text(), "Läser egenskaper")
            self.assertEqual(window.bar.value() / window.bar.maximum(), 0.25)
            self.assertIs(QApplication.activeModalWidget(), window)
            self.assertIsNone(QApplication.overrideCursor(), "Avbryt ska gå att klicka på")
        self.assertIsNone(self.window())

    def test_cancel_and_escape_stop_the_step_once(self):
        for stop in (lambda window: window.cancel_button.click(), lambda window: window.reject(), lambda window: window.close()):
            with self.assertRaises(progress.Cancelled):
                with busy(None, "Exporterar", cancellable=True):
                    progress.report("Läser", now=True)
                    window = self.window()
                    stop(window)
                    self.assertTrue(window.isVisible(), "ligger kvar tills momentet har städat efter sig")
                    progress.report("Läser mer")
        self.assertIsNone(self.window())
        self.assertIsNone(QApplication.overrideCursor())

    def test_a_step_that_must_finish_has_no_cancel_button(self):
        with busy(None, "Checkar in planen"):
            progress.report("Skriver", now=True)
            window = self.window()
            self.assertFalse(window.cancel_button.isVisible())
            window.reject()
            window.close()
            progress.report("Skriver mer", now=True)
            self.assertTrue(window.isVisible())

    def test_a_step_inside_another_uses_the_same_window(self):
        with busy(None, "Öppnar planen"):
            progress.report("Läser", now=True)
            window = self.window()
            with busy(None, "Hämtar"):
                progress.report("Hämtar", now=True)
                self.assertIs(self.window(), window)
            self.assertTrue(window.isVisible())


if __name__ == "__main__":
    unittest.main()
