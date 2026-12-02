"""Katalogversioner: samma katalog, men bara de bestämmelser som gällde ett visst datum, och poster från äldre kataloger
som följer med utan att kunna väljas (modulen är ren Python)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rita_detaljplan.core import catalog as cat  # noqa: E402

BUNDLED = ROOT / "rita_detaljplan" / "data" / "planbestammelsekatalog.json"


def entry(entry_id, borjar="2015-01-02", slutar="", typ="Användningsbestämmelse", geometri="Yta/Volym", **extra):
    return cat.CatalogEntry(id=entry_id, kod=extra.pop("kod", entry_id), formulering=extra.pop("formulering", entry_id),
                            typ=typ, anvandningsform=extra.pop("anvandningsform", "Kvartersmark"), geometrityp=geometri,
                            borjar_galla=borjar, slutar_galla=slutar, **extra)


def catalog(*entries):
    return cat.Catalog(7, "20251201", "2025-12-01", list(entries))


class VersionFilterTests(unittest.TestCase):
    def setUp(self):
        self.catalog = catalog(
            entry("gammal", "2015-01-02", "2020-09-30"),        # upphörde före första versionen
            entry("hela", "2015-01-02"),                          # gäller hela tiden
            entry("nyare", "2022-11-01"),                         # tillkom i version 2022-11-01
            entry("ersatt", "2015-01-02", "2022-10-31"),          # upphörde dagen före 2022-11-01
        )

    def ids(self, view, **kwargs):
        return sorted(e.id for e in view.search(**kwargs))

    def test_the_latest_version_shows_only_current_provisions(self):
        self.assertEqual(self.ids(self.catalog), ["hela", "nyare"])
        self.assertEqual(self.ids(self.catalog.at("")), ["hela", "nyare"])
        self.assertEqual(self.ids(self.catalog.at(None)), ["hela", "nyare"])

    def test_an_older_version_shows_what_was_valid_that_day(self):
        self.assertEqual(self.ids(self.catalog.at("2020-10-01")), ["ersatt", "hela"])
        self.assertEqual(self.ids(self.catalog.at("2021-10-14")), ["ersatt", "hela"])
        self.assertEqual(self.ids(self.catalog.at("2022-11-01")), ["hela", "nyare"])

    def test_the_last_day_a_provision_applied_still_counts_and_the_day_after_does_not(self):
        self.assertEqual(self.ids(self.catalog.at("2020-09-30")), ["ersatt", "gammal", "hela"])
        self.assertEqual(self.ids(self.catalog.at("2020-10-01")), ["ersatt", "hela"])

    def test_a_version_is_a_view_and_does_not_change_the_catalog(self):
        view = self.catalog.at("2020-10-01")
        self.assertIsNot(view, self.catalog)
        self.assertEqual(self.ids(self.catalog), ["hela", "nyare"])
        self.assertIs(self.catalog.at(None), self.catalog)
        self.assertEqual(len(view), len(self.catalog))

    def test_get_finds_every_provision_whatever_the_version(self):
        view = self.catalog.at("2020-10-01")
        self.assertEqual(view.get("nyare").id, "nyare")
        self.assertEqual(view.get("gammal").id, "gammal")

    def test_include_historic_overrides_the_version(self):
        self.assertEqual(self.ids(self.catalog.at("2022-11-01"), include_historic=True),
                         ["ersatt", "gammal", "hela", "nyare"])

    def test_the_forms_follow_the_version(self):
        catalog_ = catalog(entry("a", anvandningsform="Kvartersmark"),
                           entry("b", "2015-01-02", "2020-09-30", anvandningsform="Vattenområde"))
        self.assertEqual(catalog_.forms(), ["Kvartersmark"])
        self.assertEqual(catalog_.at("2020-09-30").forms(), ["Kvartersmark", "Vattenområde"])

    def test_the_versions_are_listed_oldest_first_and_have_names(self):
        dates = [date for date, _ in cat.VERSIONS]
        self.assertEqual(dates, sorted(dates))
        self.assertIn("2020-10-01", dates)
        self.assertIn("senaste", cat.version_label("").lower())
        self.assertIn(dates[-1], cat.version_label(""))
        self.assertEqual(cat.version_label("2022-11-01"), "Version 2022-11-01")


class CarriedEntryTests(unittest.TestCase):
    """Poster som inte kan väljas men följer med en äldre plan: äldre (ingen geometrityp) och administrativa."""

    def setUp(self):
        self.old_use = entry("gammal-an", slutar="2020-09-30", geometri="")
        self.old_property = entry("gammal-eg", slutar="2020-09-30", typ="Egenskapsbestämmelse", geometri="")
        self.admin = entry("adm", slutar="2020-09-30", typ="Administrativ bestämmelse", geometri="")
        self.transition = entry("ovr", slutar="2020-09-30", typ="Övergångsbestämmelse", geometri="")
        self.current = entry("ny", typ="Egenskapsbestämmelse")

    def test_old_and_administrative_entries_are_carried_but_not_deliverable(self):
        for item in (self.old_use, self.old_property, self.admin):
            self.assertTrue(item.carried, item.id)
            self.assertFalse(item.deliverable, item.id)

    def test_a_current_entry_and_a_transition_provision_are_not_carried(self):
        self.assertFalse(self.current.carried)
        self.assertTrue(self.current.deliverable)
        self.assertFalse(self.transition.carried, "övergångsbestämmelser kan inte levereras alls")
        self.assertFalse(self.transition.fits_layer("egenskap_yta"))

    def test_carried_entries_are_never_in_the_lists(self):
        catalog_ = catalog(self.old_use, self.old_property, self.admin, self.current)
        for version in (None, "2020-09-30"):
            self.assertEqual([e.id for e in catalog_.at(version).search()], ["ny"])
            self.assertEqual([e.id for e in catalog_.at(version).search(include_historic=True)], ["ny"])

    def test_an_old_use_fits_the_use_layer_only(self):
        self.assertTrue(self.old_use.fits_layer("anvandning_yta"))
        self.assertFalse(self.old_use.fits_layer("egenskap_yta"))

    def test_an_old_property_and_an_administrative_entry_fit_the_property_layers_only(self):
        for item in (self.old_property, self.admin):
            self.assertTrue(item.fits_layer("egenskap_yta"), item.id)
            self.assertTrue(item.fits_layer("egenskap_linje"), item.id)
            self.assertFalse(item.fits_layer("anvandning_yta"), item.id)

    def test_an_entry_with_a_known_geometry_keeps_its_one_layer(self):
        self.assertTrue(self.current.fits_layer("egenskap_yta"))
        self.assertFalse(self.current.fits_layer("anvandning_yta"))
        self.assertFalse(self.current.fits_layer("egenskap_linje"))

    def test_only_administrative_entries_are_administrative(self):
        self.assertTrue(self.admin.is_administrative)
        self.assertEqual(self.admin.delivery_type, "administrativ bestämmelse")
        self.assertFalse(self.old_property.is_administrative)


class BundledCatalogTests(unittest.TestCase):
    """Den medföljande katalogen är hela katalogen: alla poster som funnits."""

    @classmethod
    def setUpClass(cls):
        cls.catalog = cat.Catalog.load(BUNDLED)

    def test_it_holds_ceased_entries_too(self):
        self.assertTrue(self.catalog.has_historic)
        self.assertGreater(len(self.catalog), 3000)

    def test_the_default_list_is_still_only_current_deliverable_provisions(self):
        found = self.catalog.search()
        self.assertTrue(found)
        self.assertTrue(all(e.is_current and e.deliverable and not e.tolkning for e in found))

    def test_every_version_has_provisions_to_choose_from(self):
        for date, _ in cat.VERSIONS:
            self.assertGreater(len(self.catalog.at(date).search()), 500, date)

    def test_nothing_in_a_version_is_valid_outside_it(self):
        for date, _ in cat.VERSIONS:
            self.assertTrue(all(e.valid_on(date) for e in self.catalog.at(date).search()), date)

    def test_the_ceased_entries_from_before_2020_are_carried_not_chosen(self):
        old = [e for e in self.catalog.entries if e.slutar_galla and e.slutar_galla < "2020-10-01"]
        self.assertGreater(len(old), 2000)
        self.assertTrue(all(not e.deliverable for e in old))
        self.assertTrue(all(e.carried for e in old if e.delivery_type), "alla utom övergångsbestämmelserna")

    def test_the_latest_listed_version_matches_the_release(self):
        self.assertEqual(cat.VERSIONS[-1][0], "2025-12-01")
        self.assertEqual(self.catalog.published[:10], "2025-12-01")

    def test_it_round_trips_through_json(self):
        again = cat.Catalog.from_json(self.catalog.to_json())
        self.assertEqual(len(again), len(self.catalog))
        self.assertEqual(json.loads(again.to_json())["release_id"], self.catalog.release_id)


if __name__ == "__main__":
    unittest.main()
