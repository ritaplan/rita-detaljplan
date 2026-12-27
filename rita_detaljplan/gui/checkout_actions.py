"""Checka ut och checka in en databasplan: dialogerna och flödet runt ``core.checkout``.

Flödet styrs härifrån men alla frågor till användaren går via ``_ask_*``-metoderna, så att de kan bytas ut i tester."""
from __future__ import annotations

from typing import Callable, Optional

from ..controller import PlanController
from ..core import checkout as co
from ..core import progress
from ..core.storage import PostgisError
from .dialog_window import MessageBox as QMessageBox
from .progress_window import busy
from .richtext import plain
from .window_driver import ours

CHECK_IN, DISCARD, CANCEL = "in", "discard", "cancel"


class CheckoutActions:
    cancelled = False  # användaren avbröt den senaste utcheckningen

    def __init__(self, controller: PlanController, report: Callable[[str, bool], None], parent=None,
                 after: Optional[Callable[[], None]] = None):
        self.controller = controller
        self.report = report
        self.parent = parent
        self.after = after or (lambda: None)

    # -- läge ----------------------------------------------------------------------------------
    @property
    def project(self):
        return self.controller.project

    def state(self) -> str:
        return co.state(self.project)

    # -- frågor (byts ut i tester) -----------------------------------------------------------------
    def _ask_yes_no(self, title: str, text: str, yes: str = "Ja", no: str = "Avbryt") -> bool:
        box = ours(plain(QMessageBox(self.parent)))
        box.setWindowTitle(title)
        box.setText(text)
        yes_button = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        box.addButton(no, QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is yes_button

    def _ask_break_lock(self, lock: Optional[co.Lock]) -> bool:
        """Planen är utcheckad av någon annan. Returnerar True om låset ska brytas."""
        who = lock.describe() if lock is not None else "någon annan"
        box = ours(plain(QMessageBox(self.parent)))
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Planen är utcheckad")
        box.setText(f"Planen är utcheckad av {who}.")
        box.setInformativeText("Bara en kan redigera planen åt gången. Vänta tills den har checkats in, eller bryt "
                               "låset om utcheckningen är övergiven. Bryter du låset kan den andra inte längre "
                               "checka in sina ändringar.")
        box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
        breaking = box.addButton("Bryt låset…", QMessageBox.ButtonRole.DestructiveRole)
        box.exec()
        if box.clickedButton() is not breaking:
            return False
        return self._ask_yes_no("Bryt låset", f"Vill du bryta låset som tillhör {who}? Deras ändringar som inte har "
                                              "checkats in går inte att lämna in efteråt.", "Bryt låset")

    def _ask_check_in(self) -> str:
        box = ours(QMessageBox(self.parent))
        box.setWindowTitle("Checka in planen")
        box.setText("Vad vill du göra med den utcheckade planen?")
        box.setInformativeText("Checka in skriver planen till databasen och släpper låset. Kasta utcheckningen släpper "
                               "låset utan att spara något: ändringarna i den lokala kopian går förlorade.")
        do_in = box.addButton("Checka in", QMessageBox.ButtonRole.AcceptRole)
        do_discard = box.addButton("Kasta utcheckningen…", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Avbryt", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        return CHECK_IN if clicked is do_in else DISCARD if clicked is do_discard else CANCEL

    # -- flöden --------------------------------------------------------------------------------------
    def check_out(self, confirm: bool = True) -> bool:
        """Checkar ut planen för redigering (eller tar upp en tidigare utcheckning). True om planen nu är utcheckad.

        ``confirm=False`` hoppar över frågan "Checka ut planen?" när användaren redan har bett om utcheckningen (t.ex.
        med "Checka ut och öppna" i dialogen för att öppna en plan)."""
        if self.state() == co.LOCAL:
            return True
        if self.state() != co.DATABASE:
            self.report("Planen ligger i en fil och behöver inte checkas ut.", False)
            return False
        if self.controller.editing:
            self.report("Avsluta redigeringen först.", True)
            return False
        plan = co.db_source(self.project)
        if plan is None:
            self.report("Hittar inte databasanslutningen för planen bland QGIS sparade anslutningar.", True)
            return False
        try:
            previous = co.resumable_copy(plan)
        except PostgisError as exc:
            self.report(f"Kunde inte läsa planens lås i databasen: {exc}", True)
            return False
        if previous is not None:
            path, lock = previous
            if not self._ask_yes_no("Fortsätt utcheckningen", "Du har redan checkat ut planen på den här datorn "
                                    f"({lock.since.replace('T', ' ')}). Vill du fortsätta redigera den kopian?",
                                    "Fortsätt"):
                return False
            try:
                co.resume(self.project, path, lock)
            except co.CheckoutError as exc:
                self.report(str(exc), True)
                return False
            self.report("Fortsätter med din utcheckade kopia. Checka in planen när du är klar.", False)
            self.after()
            return True
        if confirm and not self._ask_yes_no("Checka ut planen", "Planen låses för andra och en lokal kopia skapas som du "
                                            "redigerar. Det går snabbare än att rita direkt mot databasen. När du är "
                                            "klar checkar du in planen igen.", "Checka ut"):
            return False
        return self._do_check_out(retry=True)

    def _do_check_out(self, retry: bool) -> bool:
        self.cancelled = False
        try:
            with busy(self.parent, "Checkar ut planen", cancellable=True):
                path = co.check_out(self.project)
        except progress.Cancelled:
            self.cancelled = True
            self.report("Avbröt utcheckningen. Planen ligger kvar i databasen och är inte låst.", False)
            return False
        except co.LockedError as exc:
            if retry and self._ask_break_lock(exc.lock):
                try:
                    co.break_lock(co.db_source(self.project))
                except PostgisError as inner:
                    self.report(f"Kunde inte bryta låset: {inner}", True)
                    return False
                return self._do_check_out(retry=False)
            return False
        except co.CheckoutError as exc:
            self.report(str(exc), True)
            return False
        self.report(f"Checkade ut planen till en lokal kopia ({path.name}). Checka in den när du är klar.", False)
        self.after()
        return True

    def check_in(self) -> bool:
        """Checkar in planen (eller kastar utcheckningen). True om planen är tillbaka i databasen."""
        if self.state() != co.LOCAL:
            self.report("Planen är inte utcheckad.", True)
            return False
        if self.controller.editing:
            self.report("Avsluta redigeringen först (spara eller kasta ändringarna).", True)
            return False
        choice = self._ask_check_in()
        if choice == CANCEL:
            return False
        if choice == DISCARD:
            if not self._ask_yes_no("Kasta utcheckningen", "Ändringarna i den lokala kopian tas bort och går inte att "
                                    "få tillbaka. Vill du kasta utcheckningen?", "Kasta"):
                return False
            return self._finish(co.discard, "Kastar utcheckningen", "Kastade utcheckningen. Planen är oförändrad i databasen.")
        return self._finish(co.check_in, "Checkar in planen", "Checkade in planen i databasen.")

    def _finish(self, action, title: str, done_text: str) -> bool:
        try:
            with busy(self.parent, title):
                path, removed = action(self.project)
        except co.CheckoutError as exc:
            self.report(str(exc) + " Din lokala kopia och låset är kvar.", True)
            return False
        self.report(done_text + ("" if removed else f" Den lokala kopian {path} kunde inte tas bort: ta bort den för hand."),
                    not removed)
        self.after()
        return True
