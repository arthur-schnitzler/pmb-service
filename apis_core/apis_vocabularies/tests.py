from io import StringIO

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
        self.assertEqual((theater.name, theater.geonames_code), ("Theater", "S.THTR"))
        self.assertEqual(placetypes.get_place_type_for_geonames_code("S.THTR"), theater)
        # an existing type with the German name gets the code
        hotel = PlaceType.objects.create(name="Hotel")
        self.assertEqual(placetypes.get_place_type_for_geonames_code("S.HTL"), hotel)
        hotel.refresh_from_db()
        self.assertEqual(hotel.geonames_code, "S.HTL")
        self.assertIsNone(placetypes.get_place_type_for_geonames_code(""))
        self.assertEqual(PlaceType.objects.count(), 2)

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

        call_command("unify_placetypes", stdout=StringIO())  # dry run
        self.assertEqual(PlaceType.objects.count(), 11)

        call_command("unify_placetypes", "--apply", stdout=StringIO())
        theater = PlaceType.objects.get(name="Theater")
        self.assertEqual(theater.geonames_code, "S.THTR")
        self.assertEqual(theater.pk, t["Theater (K.THE)"].pk, "most places wins")
        for place in (burgtheater, volkstheater, josefstadt):
            place.refresh_from_db()
            self.assertEqual(place.kind, theater)
        central.refresh_from_db()
        self.assertEqual(central.kind.name, "Kaffeehaus")
        self.assertEqual(central.kind.geonames_code, "")
        nowhere.refresh_from_db()
        self.assertIsNone(nowhere.kind)
        wien.refresh_from_db()
        self.assertEqual((wien.kind.name, wien.kind.geonames_code), ("Ortschaft", "P.PPL"))
        gebaeude = PlaceType.objects.get(geonames_code="S.BLDG")
        self.assertEqual(gebaeude.name, "Gebäude")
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
        PlaceType.objects.create(name="Theater", geonames_code="S.THTR")
        PlaceType.objects.create(name="Kaffeehaus")
        url = "/apis/vocabularies/autocomplete/placetype/normal/"
        for q in ("thea", "THTR"):
            results = self.client.get(url, {"q": q}).json()["results"]
            self.assertEqual([r["text"] for r in results], ["Theater (S.THTR)"], q)
        results = self.client.get(url, {"q": "kaffee"}).json()["results"]
        self.assertEqual([r["text"] for r in results], ["Kaffeehaus"])
