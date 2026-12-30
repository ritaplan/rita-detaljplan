"""Ångra och Gör om tar en hel åtgärd i alla lager den ändrade, och reglerna rör inte det som ångrats."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_case import INSIDE, LEFT, PLAN, RIGHT, filled, pick, pump  # noqa: E402
from test_toolbar import GuiCase  # noqa: E402

from rita_detaljplan.controller import PLAN_LAYER  # noqa: E402
from rita_detaljplan.gui.plan_toolbar import PlanToolBar  # noqa: E402

TABLES = (PLAN_LAYER, "anvandning_yta", "egenskap_yta", "bestammelse")


class UndoTests(GuiCase):
    def setUp(self):
        super().setUp()
        self.toolbar = PlanToolBar(self.iface, self.controller, lambda: self.catalog)
        self.addCleanup(pump)
        self.addCleanup(self.toolbar.deleteLater)
        self.addCleanup(self.toolbar.undo_actions.close)
        self.controller.start_editing()
        self.settle()
        self.undo = self.toolbar.undo_actions

    def settle(self):
        for _ in range(5):
            pump()

    def state(self):
        """Allt innehåll i lagren, för att jämföra före och efter."""
        return {table: sorted((f.id(), f.geometry().asWkt(3), [str(v) for v in f.attributes()])
                              for f in self.layers[table].getFeatures()) for table in TABLES}

    def draw(self, table, wkt):
        feature = super().draw(table, wkt)
        self.settle()
        return feature

    def plan(self):
        """Planområde, två användningar och en egenskapsyta med bestämmelser. Returnerar (användning, egenskap)."""
        self.draw(PLAN_LAYER, PLAN)
        use = self.draw("anvandning_yta", LEFT)
        self.draw("anvandning_yta", RIGHT)
        self.assign("anvandning_yta", use, form="Kvartersmark")
        prop = self.draw("egenskap_yta", INSIDE)
        self.assign("egenskap_yta", prop, form="Kvartersmark")
        return use, prop

    def assign(self, table, feature, **wanted):
        entry = pick(self.catalog, layer=table, **wanted)
        self.controller.add_bestammelse(table, feature.id(), entry, filled(entry))
        self.settle()

    def test_an_assignment_is_undone_completely(self):
        self.draw(PLAN_LAYER, PLAN)
        use = self.draw("anvandning_yta", LEFT)
        before = self.state()
        self.assign("anvandning_yta", use)
        after = self.state()
        self.assertNotEqual(before, after)
        self.assertTrue(self.undo.undo())
        self.settle()
        self.assertEqual(self.state(), before)
        self.assertTrue(self.undo.redo())
        self.settle()
        self.assertEqual(self.state(), after)

    def test_drawing_with_the_rules_is_one_step(self):
        self.draw(PLAN_LAYER, PLAN)
        before = self.state()
        self.draw("anvandning_yta", "MultiPolygon(((50 0, 150 0, 150 100, 50 100, 50 0)))")  # klipps mot planområdet
        self.assertAlmostEqual(self.area("anvandning_yta"), 5000)
        self.undo.undo()
        self.settle()
        self.assertEqual(self.state(), before)

    def test_dividing_a_property_at_the_use_boundary_is_one_step(self):
        self.draw(PLAN_LAYER, PLAN)
        for wkt in (LEFT, RIGHT):
            self.assign("anvandning_yta", self.draw("anvandning_yta", wkt), form="Kvartersmark")
        before = self.state()
        self.draw("egenskap_yta", "MultiPolygon(((20 10, 90 10, 90 20, 20 20, 20 10)))")
        self.assertEqual(len(self.features("egenskap_yta")), 2)
        after = self.state()
        self.assertTrue(self.undo.undo())
        self.settle()
        self.assertEqual(self.state(), before)
        self.assertTrue(self.undo.redo())
        self.settle()
        self.assertEqual(self.state(), after, "samma två delar, och ingen ny delning")

    def test_deleting_a_use_and_undoing_brings_back_what_belonged_to_it(self):
        use, _ = self.plan()
        before = self.state()
        self.layers["anvandning_yta"].deleteFeature(use.id())
        self.settle()
        self.assertEqual(len(self.features("egenskap_yta")), 0)
        self.assertEqual(len(self.features("bestammelse")), 0)
        self.assertTrue(self.undo.undo())
        self.settle()
        self.assertEqual(self.state(), before, "användningen, egenskapen och bestämmelserna är tillbaka")

    def test_everything_can_be_undone_and_redone(self):
        empty = self.state()
        self.plan()
        full = self.state()
        steps = 0
        while self.undo.act_undo.isEnabled():
            self.assertTrue(self.undo.undo())
            self.settle()
            steps += 1
        self.assertEqual((steps, self.state()), (6, empty))
        while self.undo.act_redo.isEnabled():
            self.assertTrue(self.undo.redo())
            self.settle()
        self.assertEqual(self.state(), full)

    def test_native_undo_of_an_assignment_takes_the_whole_step(self):
        self.draw(PLAN_LAYER, PLAN)
        use = self.draw("anvandning_yta", LEFT)
        before = self.state()
        self.assign("anvandning_yta", use)
        self.layers["anvandning_yta"].undoStack().undo()
        self.settle()
        self.assertEqual(self.state(), before)

    def test_saving_ends_the_history(self):
        self.plan()
        self.assertEqual(self.controller.stop_editing(True), [])
        self.settle()
        self.assertFalse(self.undo.act_undo.isEnabled())
        self.assertFalse(self.undo.undo())


if __name__ == "__main__":
    unittest.main()
