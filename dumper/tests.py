from unittest import mock

import requests
from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from apis_core.apis_entities.models import Place
from apis_core.apis_metainfo.models import Uri
from apis_core.apis_vocabularies.models import PlaceType
from dumper.management.commands.add_gn_feature_codes import add_place_types
from dumper.utils import gsheet_to_df, process_beacon
from normdata.utils import import_from_normdata

client = Client()
USER = {"username": "testuser", "password": "password", "is_active": True}
BAHR = {"name": "Schnitzler", "first_name": "Hermann", "start_date_written": "1900"}

ENTITY_TYPES = ["person", "place", "event", "work", "institution"]

MODELS = list(apps.all_models["apis_entities"].values())
MEDIA_ROOT = settings.MEDIA_ROOT


TEST_CSV = "hansi.csv"


class DumperTestCase(TestCase):
    def test_01_dl_gsheet(self):
        sheet_id = "1QVb62GiWx9MdEGUNTKaFsZ10rfV-s-PJW3QmVKG2EUQ"
        df = gsheet_to_df(sheet_id)
        df.to_csv(TEST_CSV, index=False)
        self.assertTrue("foo" in list(df.keys()))

    def test_03_beacon(self):
        import_from_normdata("https://d-nb.info/gnd/118757393", "person")
        domain = "thun-korrespondenz"
        processed = process_beacon(
            "https://thun-korrespondenz.acdh.oeaw.ac.at/beacon.txt", domain=domain
        )
        self.assertTrue(processed > 0)

    def test_05_startpage(self):
        url = reverse("dumper:home")
        response = client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_06_login_and_out(self):
        rv = self.client.get(reverse("dumper:home"))
        self.assertEqual(rv.status_code, 200)
        self.assertContains(rv, "Personen der Moderne Basis")
        rv = self.client.get(reverse("dumper:user_login"))
        self.assertContains(rv, "Username")
        form_data = {"username": "temporary", "password": "temporary"}
        rv = self.client.post(reverse("dumper:user_login"), form_data, follow=True)
        rv = self.client.get(reverse("dumper:user_logout"), follow=True)
        self.assertContains(rv, "Küss die Hand")
        form_data = {"username": "whatever", "password": USER["password"]}
        rv = self.client.post(reverse("dumper:user_login"), form_data, follow=True)
        self.assertContains(rv, "user does not exist")

    def test_07_imprint(self):
        url = reverse("dumper:imprint")
        response = client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_08_imprint(self):
        url = reverse("dumper:about")
        response = client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_09_imprint(self):
        url = reverse("dumper:export")
        response = client.get(url)
        self.assertEqual(response.status_code, 200)


COMMAND = "dumper.management.commands.add_gn_feature_codes"


def instance_of(*item_ids):
    return {
        "P31": [{"mainsnak": {"datavalue": {"value": {"id": x}}}} for x in item_ids]
    }


class AddPlaceTypesTestCase(TestCase):
    """the daily cron gives places without type one (#607)"""

    def setUp(self):
        self.theater = PlaceType.objects.create(name="S.THTR")  # Q24354
        self.restaurant = PlaceType.objects.create(name="S.REST")
        self.kaffeehaus = PlaceType.objects.create(
            name="Kaffeehaus", wikidata_id="Q261335"
        )

    def place(self, name, kind=None, **uris):
        place = Place.objects.create(name=name, kind=kind)
        for domain, uri in uris.items():
            Uri.objects.create(uri=uri, domain=domain, entity=place)
        return place

    def run_cron(self, claims, codes):
        def feature_code(uri):
            # codes: {geonames id: code or exception}
            code = codes[uri.rstrip("/").split("/")[-1]]
            if isinstance(code, Exception):
                raise code
            return code

        with (
            mock.patch(f"{COMMAND}.fetch_wikidata_claims", **claims) as fetch,
            mock.patch(
                "normdata.utils.geonames_feature_code", side_effect=feature_code
            ),
        ):
            typed = add_place_types()
        return typed, fetch

    def test_add_place_types(self):
        theater = self.place("Theater", geonames="https://www.geonames.org/1")
        cafe = self.place("Café", wikidata="https://www.wikidata.org/entity/Q2")
        fallback = self.place(
            "Burgtheater",
            geonames="https://www.geonames.org/3",
            wikidata="https://www.wikidata.org/entity/Q3",
        )
        by_hand = self.place(
            "Restaurant", self.restaurant, wikidata="http://www.wikidata.org/entity/Q4"
        )
        unknown = self.place("?", wikidata="https://www.wikidata.org/entity/Q5")
        gnd_only = self.place("GND", gnd="https://d-nb.info/gnd/1")
        without_uri = self.place("ohne")
        claims = {
            "Q2": instance_of("Q11707", "Q261335"),
            "Q3": instance_of("Q24354"),
            "Q4": instance_of("Q261335"),
        }
        codes = {"1": "S.THTR", "3": requests.exceptions.Timeout()}
        typed, fetch = self.run_cron({"return_value": claims}, codes)
        self.assertEqual(typed, 3)
        self.assertEqual(sorted(fetch.call_args.args[0]), ["Q2", "Q3", "Q5"])
        expected = [
            (theater, self.theater),
            (cafe, self.kaffeehaus),
            (fallback, self.theater),
            (by_hand, self.restaurant),
            (unknown, None),
            (gnd_only, None),
            (without_uri, None),
        ]
        for place, kind in expected:
            place.refresh_from_db()
            self.assertEqual(place.kind, kind, place.name)

    def test_wikidata_unreachable(self):
        theater = self.place("Theater", geonames="https://www.geonames.org/1")
        cafe = self.place("Café", wikidata="https://www.wikidata.org/entity/Q2")
        codes = {"1": "S.THTR"}
        typed, _ = self.run_cron(
            {"side_effect": requests.exceptions.ConnectionError}, codes
        )
        self.assertEqual(typed, 1)
        theater.refresh_from_db()
        cafe.refresh_from_db()
        self.assertEqual((theater.kind, cafe.kind), (self.theater, None))

    def test_command(self):
        with (
            mock.patch(f"{COMMAND}.add_place_types") as add,
            mock.patch(f"{COMMAND}.write_report") as report,
        ):
            call_command("add_gn_feature_codes")
        add.assert_called_once_with()
        self.assertEqual(report.call_args.args[0][0], "add_gn_feature_codes.py")
