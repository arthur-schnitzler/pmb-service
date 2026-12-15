import csv
import tempfile
from io import StringIO
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase

from apis_core.apis_entities.models import Place
from apis_core.apis_vocabularies import placetypes
from apis_core.apis_vocabularies.models import (
    PlaceType,
    ProfessionType,
    VocabsBaseClass,
)


class ProfessionTypeTests(TestCase):
    def test_cannot_create_duplicate_profession_type_name(self):
        ProfessionType.objects.create(name="Editor")

        with self.assertRaises(ValidationError):
            ProfessionType.objects.create(name="Editor")

    def test_can_update_existing_profession_type_without_false_duplicate(self):
        profession = ProfessionType.objects.create(name="Translator")
        profession.description = "Updated"
        profession.save()

        self.assertEqual(ProfessionType.objects.count(), 1)

    def test_normalized_duplicate_name_is_rejected(self):
        ProfessionType.objects.create(name="Café")

        decomposed = "Cafe\u0301"
        with self.assertRaises(ValidationError):
            ProfessionType.objects.create(name=decomposed)


class PlaceTypeVocabularyTests(TestCase):
    """one German place type vocabulary with GeoNames codes (#607)"""

    def legacy(self, *names):
        """place types as they are in the database before #607"""
        types = {}
        for name in names:
            place_type = PlaceType(name=name)
            VocabsBaseClass.save(place_type)  # without the checks of #607
            types[name] = place_type
        return types

    def test_feature_code_table_is_complete_and_unique(self):
        codes = placetypes.feature_codes()
        names = [row["name"] for row in codes.values()]
        self.assertEqual(len(codes), 684)
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(
            len(names), len({n.casefold() for n in names}), "names differ only by case"
        )
        for row in codes.values():
            self.assertTrue(row["name"].strip())
            self.assertNotRegex(row["name"], placetypes.GEONAMES_CODE_RE)

    def test_wikidata_ids_in_tables(self):
        codes = placetypes.feature_codes()
        with_id = [row for row in codes.values() if row["wikidata"]]
        self.assertGreater(len(with_id), 650)
        for row in with_id:
            self.assertRegex(row["wikidata"], placetypes.WIKIDATA_ID_RE)
        self.assertEqual(codes["S.THTR"]["wikidata"], "Q24354")
        self.assertEqual(codes["S.CSTL"]["wikidata"], "Q23413")  # Burg
        terms = placetypes.pmb_terms()
        self.assertEqual(terms["Kaffeehaus"], "Q261335")
        for name, wikidata_id in terms.items():
            # PMB terms are exactly those GeoNames does not know
            self.assertEqual(placetypes.resolve(name), (name, ""), name)
            if wikidata_id:
                self.assertRegex(wikidata_id, placetypes.WIKIDATA_ID_RE)

    def test_aliases_point_into_the_vocabulary(self):
        for alias, target in placetypes.ALIASES.items():
            self.assertNotIn(alias, placetypes.code_by_name(), alias)
            if target is not None:
                self.assertNotIn(target, placetypes.ALIASES, target)

    def test_resolve(self):
        cases = {
            "S.THTR": ("Theater", "S.THTR"),
            "Theater (K.THE)": ("Theater", "S.THTR"),
            "Theater": ("Theater", "S.THTR"),
            "T.ISL [Insel]": ("Insel", "T.ISL"),
            "H.STRT (Meerenge)": ("Meerenge", "H.STRT"),
            "Strand (N.STR)": ("Strand", "T.BCH"),
            "Besiedelter Ort (A.BSO)": ("Ortschaft", "P.PPL"),
            "Teil eines besiedelten Ortes (A.BSOX)": ("Ortsteil", "P.PPLX"),
            "P.PPLA2": ("Hauptort einer Verwaltungseinheit 2. Ordnung", "P.PPLA2"),
            "P.PPLC": ("Hauptstadt", "P.PPLC"),
            "Monument (K.MON)": ("Denkmal", "S.MNMT"),
            "Kaffeehaus (K.KAF)": ("Kaffeehaus", ""),
            "Verlag": ("Verlag", ""),
            "Gefängnis": ("Gefängnis", "S.PRN"),
            "Rathaus (K.RTH)": ("Rathaus", "S.GOVL"),
        }
        for name, expected in cases.items():
            self.assertEqual(placetypes.resolve(name), expected, name)
        self.assertIsNone(placetypes.resolve("kein passender Code gefunden"))
        self.assertIsNone(placetypes.resolve("no type provided"))

    def test_save_turns_raw_code_into_german_name(self):
        place_type = PlaceType.objects.create(name="S.THTR")
        self.assertEqual(place_type.name, "Theater")
        self.assertEqual(place_type.geonames_code, "S.THTR")
        self.assertIn("theater", place_type.description)

    def test_save_normalizes_and_checks_wikidata_id(self):
        theater = PlaceType.objects.create(name="S.THTR")
        self.assertEqual(theater.wikidata_id, "Q24354")
        verlag = PlaceType.objects.create(
            name="Verlag", wikidata_id="http://www.wikidata.org/entity/q2085381"
        )
        self.assertEqual(verlag.wikidata_id, "Q2085381")
        self.assertEqual(verlag.wikidata_url, "https://www.wikidata.org/wiki/Q2085381")
        with self.assertRaises(ValidationError):
            PlaceType.objects.create(name="Kino", wikidata_id="Kino")
        # the same item may stand for more than one type (Bucht, Buchten)
        PlaceType.objects.create(name="Verlagshaus", wikidata_id="Q2085381")

    def test_save_keeps_what_was_entered_for_a_raw_code(self):
        hotel = PlaceType.objects.create(
            name="S.HTL", description="eigene Beschreibung", wikidata_id="Q1"
        )
        self.assertEqual((hotel.name, hotel.geonames_code), ("Hotel", "S.HTL"))
        self.assertEqual(hotel.description, "eigene Beschreibung")
        self.assertEqual(hotel.wikidata_id, "Q1")
        self.assertEqual(PlaceType.objects.create(name="Lokal").wikidata_url, "")

    def test_save_rejects_duplicate_name_and_code(self):
        PlaceType.objects.create(name="Theater", geonames_code="S.THTR")
        with self.assertRaises(ValidationError):
            PlaceType.objects.create(name="Theater")
        with self.assertRaises(ValidationError):
            PlaceType.objects.create(name="Schauspielhaus", geonames_code="S.THTR")
        with self.assertRaises(ValidationError):
            PlaceType.objects.create(name="S.THTR")
        kaffeehaus = PlaceType.objects.create(name="Kaffeehaus")
        kaffeehaus.description = "Wiener Kaffeehaus"
        kaffeehaus.save()
        PlaceType.objects.create(name="Verlag")  # empty codes may repeat

    def test_type_for_geonames_code(self):
        theater = placetypes.get_place_type_for_geonames_code("S.THTR")
        self.assertEqual(
            (theater.name, theater.geonames_code, theater.wikidata_id),
            ("Theater", "S.THTR", "Q24354"),
        )
        self.assertEqual(placetypes.get_place_type_for_geonames_code("S.THTR"), theater)
        # an existing type with the German name gets the code
        hotel = PlaceType.objects.create(name="Hotel")
        self.assertEqual(placetypes.get_place_type_for_geonames_code("S.HTL"), hotel)
        hotel.refresh_from_db()
        self.assertEqual(hotel.geonames_code, "S.HTL")
        self.assertEqual(hotel.wikidata_id, "Q27686")
        self.assertIsNone(placetypes.get_place_type_for_geonames_code(""))
        self.assertEqual(PlaceType.objects.count(), 2)

    def test_type_for_geonames_code_keeps_existing_codes(self):
        # found by name: codes entered by hand are not overwritten
        museum = PlaceType.objects.create(name="Museum", wikidata_id="Q1")
        self.assertEqual(placetypes.get_place_type_for_geonames_code("S.MUS"), museum)
        museum.refresh_from_db()
        self.assertEqual((museum.geonames_code, museum.wikidata_id), ("S.MUS", "Q1"))
        oper = PlaceType.objects.create(
            name="Oper", geonames_code="X.OPER", wikidata_id="Q2"
        )
        self.assertEqual(placetypes.get_place_type_for_geonames_code("S.OPRA"), oper)
        oper.refresh_from_db()
        self.assertEqual((oper.geonames_code, oper.wikidata_id), ("X.OPER", "Q2"))

    def test_type_for_unknown_geonames_code(self):
        # a code GeoNames added after our table: kept as it is, no guessing
        place_type = placetypes.get_place_type_for_geonames_code("S.NEWX")
        self.assertEqual(
            (place_type.name, place_type.geonames_code, place_type.wikidata_id),
            ("S.NEWX", "S.NEWX", ""),
        )
        self.assertEqual(place_type.description, "")

    def test_unify(self):
        t = self.legacy(
            "S.THTR",
            "Theater (K.THE)",
            "Theater",
            "Kaffeehaus (K.KAF)",
            "kein passender Code gefunden",
            "U.SMU",
            "Postrayon",
            "Besiedelter Ort (A.BSO)",
            "P.PPL",
            "Gebäude (K.GBD)",
            "S.BLDG",
        )
        burgtheater = Place.objects.create(name="Burgtheater", kind=t["S.THTR"])
        volkstheater = Place.objects.create(
            name="Volkstheater", kind=t["Theater (K.THE)"]
        )
        josefstadt = Place.objects.create(name="Josefstadt", kind=t["Theater (K.THE)"])
        central = Place.objects.create(name="Central", kind=t["Kaffeehaus (K.KAF)"])
        nowhere = Place.objects.create(
            name="Nirgendwo", kind=t["kein passender Code gefunden"]
        )
        wien = Place.objects.create(name="Wien", kind=t["Besiedelter Ort (A.BSO)"])
        # an unused type with a used child type is not deleted (CASCADE)
        PlaceType.objects.filter(pk=t["Theater (K.THE)"].pk).update(
            parent_class=t["S.BLDG"]
        )
        # a Wikidata id entered by hand is kept
        PlaceType.objects.filter(pk=t["Gebäude (K.GBD)"].pk).update(
            wikidata_id="Q24398318"
        )

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "placetypes.csv"
            call_command("unify_placetypes", "--csv", str(log), stdout=StringIO())
            with open(log, encoding="utf-8") as f:
                logged = {row["old_name"]: row for row in csv.DictReader(f)}
        self.assertEqual(PlaceType.objects.count(), 11, "dry run changes nothing")
        self.assertEqual(len(logged), 11)
        self.assertEqual(logged["S.THTR"]["action"], "merge")
        self.assertEqual(logged["S.THTR"]["merged_into"], str(t["Theater (K.THE)"].pk))
        self.assertEqual(logged["Theater (K.THE)"]["action"], "update")
        self.assertEqual(logged["Theater (K.THE)"]["wikidata_id"], "Q24354")
        self.assertEqual(logged["kein passender Code gefunden"]["action"], "remove")
        self.assertEqual(logged["U.SMU"]["action"], "delete_unused")

        call_command("unify_placetypes", "--apply", stdout=StringIO())
        theater = PlaceType.objects.get(name="Theater")
        self.assertEqual(theater.geonames_code, "S.THTR")
        self.assertEqual(theater.wikidata_id, "Q24354")
        self.assertEqual(theater.pk, t["Theater (K.THE)"].pk, "most places wins")
        for place in (burgtheater, volkstheater, josefstadt):
            place.refresh_from_db()
            self.assertEqual(place.kind, theater)
        central.refresh_from_db()
        self.assertEqual(central.kind.name, "Kaffeehaus")
        self.assertEqual(central.kind.geonames_code, "")
        self.assertEqual(central.kind.wikidata_id, "Q261335")
        nowhere.refresh_from_db()
        self.assertIsNone(nowhere.kind)
        wien.refresh_from_db()
        self.assertEqual(
            (wien.kind.name, wien.kind.geonames_code), ("Ortschaft", "P.PPL")
        )
        gebaeude = PlaceType.objects.get(geonames_code="S.BLDG")
        self.assertEqual(gebaeude.name, "Gebäude")
        self.assertEqual(gebaeude.wikidata_id, "Q24398318")  # entered by hand
        self.assertEqual(theater.parent_class_id, gebaeude.pk)
        self.assertEqual(
            sorted(PlaceType.objects.values_list("name", flat=True)),
            ["Gebäude", "Kaffeehaus", "Ortschaft", "Theater"],
        )

        # running it again changes nothing
        out = StringIO()
        call_command("unify_placetypes", "--apply", stdout=out)
        self.assertIn("4 types", out.getvalue())
        self.assertIn("keep", out.getvalue())
        self.assertEqual(PlaceType.objects.count(), 4)

    def test_autocomplete_finds_name_and_code(self):
        PlaceType.objects.create(
            name="Theater", geonames_code="S.THTR", wikidata_id="Q24354"
        )
        PlaceType.objects.create(name="Kaffeehaus")
        url = "/apis/vocabularies/autocomplete/placetype/normal/"
        for q in ("thea", "THTR", "q24354"):
            results = self.client.get(url, {"q": q}).json()["results"]
            self.assertEqual([r["text"] for r in results], ["Theater (S.THTR)"], q)
        results = self.client.get(url, {"q": "kaffee"}).json()["results"]
        self.assertEqual([r["text"] for r in results], ["Kaffeehaus"])

    def test_type_for_wikidata_ids(self):
        restaurant = PlaceType.objects.create(name="S.REST")  # Q11707
        kaffeehaus = PlaceType.objects.create(name="Kaffeehaus", wikidata_id="Q261335")
        burg = PlaceType.objects.create(name="S.CSTL")  # Q23413
        palast = PlaceType.objects.create(name="S.PAL")  # Q16560
        find = placetypes.get_place_type_for_wikidata_ids
        self.assertEqual(find(["Q11707"]), restaurant)
        # PMB's own types are more specific than GeoNames ones
        self.assertEqual(find(["Q11707", "Q261335"]), kaffeehaus)
        # then the order of the ids
        self.assertEqual(find(["Q16560", "Q23413"]), palast)
        self.assertEqual(find(["http://www.wikidata.org/entity/Q23413"]), burg)
        # then the number of places: one item, two types (Bucht, Buchten)
        PlaceType.objects.create(name="Gasthaus", wikidata_id="Q261335")
        Place.objects.create(name="Café Central", kind=kaffeehaus)
        self.assertEqual(find(["Q261335"]), kaffeehaus)
        self.assertIsNone(find(["Q5"]))
        self.assertIsNone(find([]))
