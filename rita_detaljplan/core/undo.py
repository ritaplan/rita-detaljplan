"""Ångra och gör om en hel åtgärd, även när den ändrat flera lager.

QGIS har en ångralista per lager, och Ctrl+Z gäller bara det aktiva lagret. Men en åtgärd i pluginet ändrar ofta flera
lager: att tilldela flyttar ett objekt från ett lager till ett annat, och att ta bort en yta tar bort det som hör till den.
Ångrar man bara i ett av lagren blir planen halv. :class:`UndoHistory` lyssnar på lagrens ångralistor och slår ihop allt
som ändras i en följd till ett steg. Ett steg ångras i alla sina lager på en gång.

Ångrar man ändå med QGIS egen knapp görs resten av steget klart, så att lagren följs åt. Går det inte att avgöra vad som
hör ihop (till exempel när ett steg långt ned i listan ångrats i ett enda lager) glöms planens steg hellre än att fel
ändringar ångras; QGIS egna listor finns alltid kvar.

Varje plan har sin egen historik. Filen är gemensam för Rita Detaljplan och Rita Översiktsplan."""
from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import Callable, Hashable, Iterable, Optional

from qgis.core import QgsVectorLayer
from qgis.PyQt import sip
from qgis.PyQt.QtCore import QObject, QTimer, pyqtSignal


@dataclass(frozen=True)
class Span:
    """Ett stegs del av ett lagers ångralista: från plats ``before`` till ``after``. ``first`` och ``last`` är adresserna
    till det första och sista kommandot, för att upptäcka om de bytts ut mot andra."""
    before: int
    after: int
    first: int
    last: int


Step = dict[str, Span]  # lagrets id -> dess del av steget


def _address(stack, index: int) -> int:
    command = stack.command(index) if 0 <= index < stack.count() else None
    return sip.unwrapinstance(command) if command is not None else 0


class UndoHistory(QObject):
    """``watch`` anger planerna och deras lager. ``around`` kör en ändring utan att pluginets regler reagerar på den: det
    som ångras ska bli precis som det var, inte kontrolleras och klippas på nytt."""

    changed = pyqtSignal()

    def __init__(self, around: Optional[Callable[[Callable[[], object]], object]] = None, parent=None):
        super().__init__(parent)
        self._around = around or (lambda action: action())
        self._layers: dict[str, QgsVectorLayer] = {}
        self._plan_of: dict[str, Hashable] = {}
        self._slots: dict[str, Callable] = {}
        self._known: dict[str, int] = {}  # lagrets plats i ångralistan när det senast lästes av
        self._dirty: set[str] = set()
        self._undo: dict[Hashable, list[Step]] = {}
        self._redo: dict[Hashable, list[Step]] = {}
        self._applying = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._settle)
        self._quiet = False  # sant när inget ändrats sedan förra varvet i händelseslingan

    # -- vilka lager som följs ----------------------------------------------------------
    def watch(self, plans: dict[Hashable, Iterable[QgsVectorLayer]]) -> None:
        """Följer lagren i planerna. Lager som inte längre är med glöms, tillsammans med stegen de ingår i."""
        wanted = {layer.id(): (plan, layer) for plan, layers in plans.items() for layer in layers}
        for layer_id in list(self._layers):
            if layer_id not in wanted or self._layers[layer_id] is not wanted[layer_id][1] \
                    or self._plan_of[layer_id] != wanted[layer_id][0]:
                self._forget(layer_id)
        for layer_id, (plan, layer) in wanted.items():
            if layer_id in self._layers:
                continue
            slot = partial(self._index_changed, layer_id)
            self._layers[layer_id], self._plan_of[layer_id], self._slots[layer_id] = layer, plan, slot
            self._known[layer_id] = layer.undoStack().index()
            layer.undoStack().indexChanged.connect(slot)

    def close(self) -> None:
        """Slutar följa alla lager (när pluginet stängs av)."""
        self._timer.stop()
        self.watch({})

    def _forget(self, layer_id: str) -> None:
        self._drop_steps(layer_id)
        layer, slot = self._layers.pop(layer_id), self._slots.pop(layer_id)
        self._plan_of.pop(layer_id)
        self._known.pop(layer_id)
        self._dirty.discard(layer_id)
        if not sip.isdeleted(layer):
            try:
                layer.undoStack().indexChanged.disconnect(slot)
            except (TypeError, RuntimeError):
                pass

    def _stack(self, layer_id: str):
        layer = self._layers.get(layer_id)
        return layer.undoStack() if layer is not None and not sip.isdeleted(layer) else None

    # -- ändringar i lagren blir steg -----------------------------------------------------
    def _index_changed(self, layer_id: str, *_) -> None:
        if self._applying or sip.isdeleted(self._timer):  # verktygsfältet kan vara borta före lagren
            return
        self._dirty.add(layer_id)
        self._quiet = False
        if not self._timer.isActive():
            self._timer.start()

    def _settle(self) -> None:
        """Reglerna rättar en ny eller ändrad yta först i nästa varv av händelseslingan. Steget är klart när ett helt varv
        gått utan fler ändringar."""
        if not self._quiet:
            self._quiet = True
            self._timer.start()
            return
        self.flush()

    def flush(self) -> None:
        """Gör ett steg av det som ändrats sedan sist."""
        self._timer.stop()
        dirty, self._dirty = self._dirty, set()
        if not dirty:
            return
        by_plan: dict[Hashable, list[str]] = {}
        for layer_id in dirty:
            if self._stack(layer_id) is not None:
                by_plan.setdefault(self._plan_of[layer_id], []).append(layer_id)
        for plan, layer_ids in by_plan.items():
            self._record(plan, layer_ids)
        self.changed.emit()

    def _record(self, plan: Hashable, layer_ids: list[str]) -> None:
        grown, shrunk = [], []
        for layer_id in layer_ids:
            stack = self._stack(layer_id)
            if stack.count() == 0:  # sparat eller kastat: det går inte längre att ångra i lagret
                self._drop_steps(layer_id)
                self._known[layer_id] = 0
            elif stack.index() > self._known[layer_id]:
                grown.append(layer_id)
            elif stack.index() < self._known[layer_id]:
                shrunk.append(layer_id)
        if shrunk:
            if grown or not self._finish_undo(plan, shrunk):
                self._undo.pop(plan, None)
                self._redo.pop(plan, None)
        elif grown and not self._finish_redo(plan, grown):
            step = {}
            for layer_id in grown:
                stack, before = self._stack(layer_id), self._known[layer_id]
                step[layer_id] = Span(before, stack.index(), _address(stack, before), _address(stack, stack.index() - 1))
            self._undo.setdefault(plan, []).append(step)
            self._redo.pop(plan, None)
        for layer_id in layer_ids:
            self._known[layer_id] = self._stack(layer_id).index()

    def _drop_steps(self, layer_id: str) -> None:
        """Lagrets ångralista är tömd: stegen det ingår i går inte att ångra, och inte heller de som gjordes före dem."""
        plan = self._plan_of[layer_id]
        for steps in (self._undo.get(plan, []), self._redo.get(plan, [])):
            last = max((i for i, step in enumerate(steps) if layer_id in step), default=-1)
            del steps[:last + 1]

    # -- QGIS egen ångra -----------------------------------------------------------------
    def _finish_undo(self, plan: Hashable, shrunk: list[str]) -> bool:
        """QGIS ångrade i ett lager: ångrar resten av steget i de andra lagren. Falskt om det inte går att avgöra vad som
        hör ihop."""
        steps = self._undo.get(plan, [])

        def left(step: Step) -> bool:
            return any(i in step and self._stack(i).index() < step[i].after for i in shrunk)

        while steps and left(steps[-1]):
            step = steps[-1]
            if any(i not in shrunk and not self._at_end(i, span) for i, span in step.items()):
                return False
            self._move(step, back=True)
            self._redo.setdefault(plan, []).append(steps.pop())
        return not any(left(step) for step in steps)

    def _finish_redo(self, plan: Hashable, grown: list[str]) -> bool:
        """QGIS gjorde om i ett lager: gör om resten av steget i de andra lagren. Falskt om det är en ny ändring."""
        steps = self._redo.get(plan, [])
        if not steps:
            return False
        step = steps[-1]
        for layer_id in grown:
            span = step.get(layer_id)
            if span is None or self._known[layer_id] != span.before or self._stack(layer_id).index() > span.after \
                    or _address(self._stack(layer_id), span.before) != span.first:
                return False
        if any(i not in grown and not self._at_start(i, span) for i, span in step.items()):
            return False
        self._move(step, back=False)
        self._undo.setdefault(plan, []).append(steps.pop())
        return True

    def plan_of(self, layer) -> Optional[Hashable]:
        """Planen lagret hör till, eller None om det inte följs."""
        return self._plan_of.get(layer.id())

    # -- ångra och gör om -----------------------------------------------------------------
    def _at_end(self, layer_id: str, span: Span) -> bool:
        stack = self._stack(layer_id)
        return stack is not None and stack.index() == span.after and _address(stack, span.after - 1) == span.last

    def _at_start(self, layer_id: str, span: Span) -> bool:
        stack = self._stack(layer_id)
        return (stack is not None and stack.index() == span.before and stack.count() >= span.after
                and _address(stack, span.before) == span.first)

    def can_undo(self, plan: Hashable) -> bool:
        steps = self._undo.get(plan)
        return bool(steps) and all(self._at_end(i, span) for i, span in steps[-1].items())

    def can_redo(self, plan: Hashable) -> bool:
        steps = self._redo.get(plan)
        return bool(steps) and all(self._at_start(i, span) for i, span in steps[-1].items())

    def undo(self, plan: Hashable) -> bool:
        """Ångrar planens senaste steg i alla lager. Falskt om det inte finns något att ångra."""
        self.flush()
        if not self.can_undo(plan):
            return False
        step = self._undo[plan].pop()
        self._move(step, back=True)
        self._redo.setdefault(plan, []).append(step)
        self.changed.emit()
        return True

    def redo(self, plan: Hashable) -> bool:
        self.flush()
        if not self.can_redo(plan):
            return False
        step = self._redo[plan].pop()
        self._move(step, back=False)
        self._undo.setdefault(plan, []).append(step)
        self.changed.emit()
        return True

    def _move(self, step: Step, back: bool) -> None:
        def move():
            for layer_id, span in step.items():
                self._stack(layer_id).setIndex(span.before if back else span.after)

        self._applying = True
        try:
            self._around(move)
        finally:
            self._applying = False
        for layer_id in step:
            self._known[layer_id] = self._stack(layer_id).index()
