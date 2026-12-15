from unittest import mock

import requests
from acdh_wikidata_pyutils import WikiDataPerson, WikiDataPlace
from AcdhArcheAssets.uri_norm_rules import get_normalized_uri
from django.test import TestCase
from pylobid.pylobid import PyLobidPerson

from apis_core.apis_entities.models import Institution, Person, Place
from apis_core.apis_metainfo.models import Uri
from apis_core.apis_relations.models import PersonWork
from apis_core.apis_vocabularies.models import PlaceType
from normdata.utils import (
    GEONAMES_TIMEOUT,
    WIKIDATA_IDS_PER_REQUEST,
    apply_preferred_labels,
    fetch_image_safely,
    fetch_wikidata_claims,
    geonames_feature_code,
    get_gender_from_pylobid,
    get_or_create_org_from_wikidata,
    get_or_create_person_from_gnd,
    get_or_create_place_from_geonames,
    get_or_create_place_from_gnd,
    get_or_create_place_from_wikidata,
    get_or_create_work_from_gnd,
    import_from_normdata,
    pick_wikidata_label,
    place_type_from_claims,
    place_type_from_wikidata,
    wikidata_geonames_uri,
    wikidata_instance_of_ids,
)

GEONAMES_URL = "https://www.geonames.org/2461464/graret-oum-sedra.html"
GND_URL = "http://lobid.org/gnd/4547867-3"
FEMALE_GND = "https://d-nb.info/gnd/128348623"
MALE_GND = "https://d-nb.info/gnd/136390307"
NO_GENDER = "https://d-nb.info/gnd/1168743451"


class NormdataTestCase(TestCase):
    def test_001_get_or_create_place_from_geonames(self):
        entity = get_or_create_place_from_geonames(GEONAMES_URL)
        self.assertEqual(entity.name, "Graret Oum Sedra")
        entity = get_or_create_place_from_geonames(GEONAMES_URL)
        entity.delete()

    def test_002_get_or_create_place_from_gnd(self):
        entity = get_or_create_place_from_gnd(GND_URL)
        self.assertEqual(entity.name, "Gramastetten")
        entity = get_or_create_place_from_gnd(GND_URL)
        entity.delete()

    def test_002a_get_or_create_place_from_gnd_no_coords(self):
        entity = get_or_create_place_from_gnd("http://lobid.org/gnd/1121703259")
        self.assertEqual(entity.name, "Dobrova", msg=f"should be {entity.name}")
        entity = get_or_create_place_from_gnd("http://lobid.org/gnd/1121703259")
        entity.delete()

    def test_003_get_gender_from_pylobid(self):
        fetched_entity = PyLobidPerson(FEMALE_GND)
        gender = get_gender_from_pylobid(fetched_entity)
        self.assertEqual("female", gender)
        fetched_entity = PyLobidPerson(MALE_GND)
        gender = get_gender_from_pylobid(fetched_entity)
        self.assertEqual("male", gender)
        fetched_entity = PyLobidPerson(NO_GENDER)
        gender = get_gender_from_pylobid(fetched_entity)
        self.assertEqual(None, gender)

    def test_004_get_or_create_person_from_gnd(self):
        gender = ["female", "male", None]
        for i, x in enumerate([FEMALE_GND, MALE_GND, NO_GENDER]):
            entity = get_or_create_person_from_gnd(x)
            gnd_uri = entity.uri_set.filter(uri__icontains=x)
            self.assertEqual(gnd_uri.count(), 1)
            self.assertEqual(entity.gender, gender[i])
        entity = get_or_create_person_from_gnd(x)

    def test_005_get_or_create_org_from_wikidata(self):
        entity = get_or_create_org_from_wikidata("https://www.wikidata.org/wiki/Q7191")
        entity = get_or_create_org_from_wikidata("https://www.wikidata.org/wiki/Q7191")
        self.assertEqual(entity.name, "Nobelpreis")

    def test_006_import_from_normdata(self):
        entity = import_from_normdata(
            "https://www.geonames.org/2516696/marisma-de-hinojos.html", "place"
        )
        self.assertTrue(entity.kind)

    def test_008_wikidata_uri_added_when_matched_via_geonames(self):
        # https://github.com/arthur-schnitzler/pmb-service/issues/231
        # Importing the "Schlossberg" (Q264176) via wikidata matches an existing
        # place by its geonames URI; the wikidata URI must still be added.
        wikidata_url = "https://www.wikidata.org/wiki/Q264176"
        wd_entity = WikiDataPlace(wikidata_url)
        place = Place.objects.create(name="Schlossberg")
        Uri.objects.create(
            uri=get_normalized_uri(wd_entity.geonames_uri),
            domain="geonames",
            entity=place,
        )
        normalized_wd = get_normalized_uri(wikidata_url)
        self.assertFalse(Uri.objects.filter(uri=normalized_wd).exists())
        entity = get_or_create_place_from_wikidata(wikidata_url)
        self.assertEqual(entity.id, place.id)
        self.assertTrue(
            Uri.objects.filter(uri=normalized_wd, entity=place).exists()
        )

    def test_007_check_for_wiengeschichte(self):
        wiengeschichte_uri = (
            "https://www.geschichtewiki.wien.gv.at/Special:URIResolver/?curid=36065"
        )
        test_uri = "https://d-nb.info/gnd/129325074"
        self.assertFalse(Uri.objects.filter(uri=wiengeschichte_uri))
        import_from_normdata(test_uri, "person")
        self.assertTrue(Uri.objects.get(uri=wiengeschichte_uri))


THUMB = "https://upload.wikimedia.org/wikipedia/commons/thumb/5/5d/Rilke.jpg/250px-Rilke.jpg"
WIKIDATA_IMPORTS = {
    "person": ("https://www.wikidata.org/wiki/Q76483", Person),
    "place": ("https://www.wikidata.org/wiki/Q1741", Place),
    "institution": ("https://www.wikidata.org/wiki/Q49108", Institution),
}


class ImportFetchesImageTestCase(TestCase):
    def test_import_stores_image(self):
        for entity_type, (url, model) in WIKIDATA_IMPORTS.items():
            with self.subTest(entity_type):
                with mock.patch(
                    "apis_core.apis_metainfo.models.fetch_image", return_value=THUMB
                ):
                    entity = import_from_normdata(url, entity_type)
                entity = model.objects.get(id=entity.id)
                self.assertEqual(entity.img_url, THUMB)
                self.assertIsNotNone(entity.img_last_checked)

    def test_failing_image_request_does_not_break_import(self):
        for entity_type, (url, model) in WIKIDATA_IMPORTS.items():
            with self.subTest(entity_type):
                with mock.patch(
                    "apis_core.apis_metainfo.models.fetch_image",
                    side_effect=ConnectionError("commons down"),
                ):
                    entity = import_from_normdata(url, entity_type)
                entity = model.objects.get(id=entity.id)
                self.assertIsNone(entity.img_url)
                self.assertIsNone(entity.img_last_checked)


class FetchImageSafelyTestCase(TestCase):
    def test_fetches_image(self):
        entity = mock.Mock()
        fetch_image_safely(entity)
        entity.fetch_image.assert_called_once_with()

    def test_failing_request_does_not_break_import(self):
        entity = mock.Mock()
        entity.fetch_image.side_effect = ConnectionError("commons down")
        fetch_image_safely(entity)


def labels(**kwargs):
    return {lang: {"language": lang, "value": value} for lang, value in kwargs.items()}


class PickWikidataLabelTestCase(TestCase):
    def test_order(self):
        all_labels = labels(fr="Vienne", en="Vienna", de="Wien", mul="Wien (mul)")
        self.assertEqual(pick_wikidata_label(all_labels), "Wien (mul)")
        del all_labels["mul"]
        self.assertEqual(pick_wikidata_label(all_labels), "Wien")
        del all_labels["de"]
        self.assertEqual(pick_wikidata_label(all_labels), "Vienna")
        del all_labels["en"]
        self.assertEqual(pick_wikidata_label(all_labels), "Vienne")
        self.assertEqual(pick_wikidata_label({}), "")


def statement(item_id, rank="normal"):
    return {
        "rank": rank,
        "mainsnak": {"datavalue": {"value": {"id": item_id}}},
    }


class ApplyPreferredLabelsTestCase(TestCase):
    def wd_entity(self, cls, attributes):
        wd_entity = mock.Mock(spec=cls)
        wd_entity.label = "english label"
        wd_entity.entity = mock.Mock(attributes=attributes)
        return wd_entity

    def test_place(self):
        wd_entity = self.wd_entity(
            WikiDataPlace, {"labels": labels(en="Vienna", de="Wien")}
        )
        apply_preferred_labels(wd_entity)
        self.assertEqual(wd_entity.label, "Wien")

    def test_person(self):
        wd_entity = self.wd_entity(
            WikiDataPerson,
            {
                "labels": labels(en="Joseph Roth", de="Joseph Roth"),
                "claims": {
                    "P735": [statement("Q1", "deprecated"), statement("Q2")],
                    "P734": [statement("Q3"), statement("Q4", "preferred")],
                },
            },
        )
        with mock.patch(
            "normdata.utils.get_json_with_retry",
            return_value={
                "entities": {
                    "Q2": {"labels": labels(en="Joseph", de="Josef")},
                    "Q4": {"labels": labels(en="Roth", mul="Roth")},
                }
            },
        ) as fetch:
            apply_preferred_labels(wd_entity)
        self.assertIn("ids=Q2|Q4", fetch.call_args.args[0])
        self.assertEqual(wd_entity.first_name, "Josef")
        self.assertEqual(wd_entity.name, "Roth")

    def test_person_without_name_items(self):
        wd_entity = self.wd_entity(
            WikiDataPerson, {"labels": labels(en="Homer", de="Homer"), "claims": {}}
        )
        with mock.patch("normdata.utils.get_json_with_retry") as fetch:
            apply_preferred_labels(wd_entity)
        fetch.assert_not_called()
        self.assertIsNone(wd_entity.first_name)
        self.assertEqual(wd_entity.name, "Homer")


class WorkCreatorFallbackTestCase(TestCase):
    """Creators of a GND work are imported via GND if Wikidata has no match
    (gnd_to_wikidata returns {}) or cannot be reached."""

    WORK_GND = "https://d-nb.info/gnd/1234567890"
    AUTHOR_GND = "https://d-nb.info/gnd/118542192"

    def _import_work(self, gnd_to_wikidata):
        fetched = mock.Mock(
            pref_name="Der arme Spielmann",
            date_of_creation="1848",
            date_of_production="1848",
            creators=[{"id": self.AUTHOR_GND, "role": "author"}],
        )
        author = Person.objects.create(name="Grillparzer", first_name="Franz")
        with (
            mock.patch("normdata.utils.PyLobidWork", return_value=fetched),
            mock.patch("normdata.utils.gnd_to_wikidata", gnd_to_wikidata),
            mock.patch(
                "normdata.utils.get_or_create_person_from_gnd", return_value=author
            ) as from_gnd,
            mock.patch(
                "normdata.utils.get_or_create_person_from_wikidata"
            ) as from_wikidata,
        ):
            work = get_or_create_work_from_gnd(self.WORK_GND)
        from_gnd.assert_called_once_with(self.AUTHOR_GND)
        from_wikidata.assert_not_called()
        self.assertTrue(
            PersonWork.objects.filter(related_person=author, related_work=work).exists()
        )

    def test_no_wikidata_match(self):
        self._import_work(mock.Mock(return_value={}))

    def test_wikidata_rate_limited(self):
        self._import_work(mock.Mock(side_effect=requests.HTTPError("429")))


GN_RDF = b"""<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
    xmlns:gn="http://www.geonames.org/ontology#">
  <gn:Feature rdf:about="https://sws.geonames.org/2761369/">
    <gn:featureCode rdf:resource="https://www.geonames.org/ontology#P.PPLC"/>
  </gn:Feature>
</rdf:RDF>"""


def gn_snak(gn_id):
    return {"snaktype": "value", "datavalue": {"value": gn_id, "type": "string"}}


class PlaceTypeFromWikidataTestCase(TestCase):
    """Wikidata imports give places a type (#607)"""

    def setUp(self):
        self.theater = PlaceType.objects.create(name="S.THTR")  # Q24354
        self.restaurant = PlaceType.objects.create(name="S.REST")
        self.kaffeehaus = PlaceType.objects.create(
            name="Kaffeehaus", wikidata_id="Q261335"
        )

    def wd_entity(self, p31=(), geonames_uri=False, gnd_uri=False, name="Ort"):
        wd_entity = mock.Mock(spec=WikiDataPlace)
        wd_entity.label = name
        wd_entity.entity = mock.Mock(
            attributes={"labels": labels(de=name), "claims": {"P31": list(p31)}}
        )
        wd_entity.geonames_uri = geonames_uri
        wd_entity.gnd_uri = gnd_uri
        wd_entity.wien_geschichte_wiki = False
        wd_entity.get_apis_entity.return_value = {
            "name": name,
            "lat": None,
            "lng": None,
        }
        return wd_entity

    def test_instance_of_ids(self):
        claims = {
            "P31": [
                statement("Q1"),
                statement("Q2", rank="deprecated"),
                {"rank": "normal", "mainsnak": {"snaktype": "somevalue"}},
                statement("Q3", rank="preferred"),
                statement("Q4"),
            ]
        }
        self.assertEqual(wikidata_instance_of_ids(claims), ["Q3", "Q1", "Q4"])
        self.assertEqual(wikidata_instance_of_ids({}), [])

    def test_geonames_feature_code(self):
        response = mock.Mock(content=GN_RDF)
        with mock.patch("normdata.utils.requests.get", return_value=response) as get:
            code = geonames_feature_code("https://www.geonames.org/2761369")
        self.assertEqual(code, "P.PPLC")
        self.assertEqual(get.call_args.kwargs["timeout"], GEONAMES_TIMEOUT)

    def test_geonames_first(self):
        wd_entity = self.wd_entity(
            p31=[statement("Q24354")], geonames_uri="https://www.geonames.org/1"
        )
        with mock.patch("normdata.utils.geonames_feature_code", return_value="P.PPLC"):
            place_type = place_type_from_wikidata(wd_entity)
        self.assertEqual(
            (place_type.name, place_type.geonames_code), ("Hauptstadt", "P.PPLC")
        )

    def test_instance_of_when_geonames_fails(self):
        wd_entity = self.wd_entity(
            p31=[statement("Q24354")], geonames_uri="https://www.geonames.org/1"
        )
        with mock.patch(
            "normdata.utils.geonames_feature_code",
            side_effect=requests.exceptions.Timeout,
        ):
            self.assertEqual(place_type_from_wikidata(wd_entity), self.theater)

    def test_geonames_uri_from_claims(self):
        claims = {
            "P1566": [
                {"rank": "deprecated", "mainsnak": gn_snak("1")},
                {"rank": "normal", "mainsnak": {"snaktype": "novalue"}},
                {"rank": "normal", "mainsnak": gn_snak("2761369")},
            ]
        }
        self.assertEqual(
            wikidata_geonames_uri(claims), "https://www.geonames.org/2761369"
        )
        self.assertIsNone(wikidata_geonames_uri({}))

    def test_geonames_from_claims_first(self):
        claims = {
            "P1566": [{"mainsnak": gn_snak("2761369")}],
            "P31": [statement("Q24354")],
        }
        with mock.patch(
            "normdata.utils.geonames_feature_code", return_value="P.PPLC"
        ) as code:
            place_type = place_type_from_claims(claims)
        code.assert_called_once_with("https://www.geonames.org/2761369")
        self.assertEqual(place_type.geonames_code, "P.PPLC")

    def test_fetch_wikidata_claims(self):
        ids = [f"Q{i}" for i in range(1, WIKIDATA_IDS_PER_REQUEST + 3)]
        answers = [
            {
                "entities": {
                    "Q1": {"id": "Q1", "claims": {"P31": [statement("Q5")]}},
                    "Q2": {"id": "Q2", "missing": ""},
                    "Q99": {"id": "Q99", "claims": {}, "redirects": {"from": "Q3"}},
                }
            },
            {"entities": {}},
        ]
        with mock.patch(
            "normdata.utils.get_json_with_retry", side_effect=answers
        ) as get:
            claims = fetch_wikidata_claims(ids + ["Q1", None])
        self.assertEqual(get.call_count, 2)
        self.assertIn("ids=Q1|Q2|", get.call_args_list[0].args[0])
        self.assertIn(
            f"ids=Q{WIKIDATA_IDS_PER_REQUEST + 1}|", get.call_args_list[1].args[0]
        )
        self.assertEqual(claims, {"Q1": {"P31": [statement("Q5")]}, "Q3": {}})
        with mock.patch("normdata.utils.get_json_with_retry") as get:
            self.assertEqual(fetch_wikidata_claims(["", "wiki", "Q0"]), {})
        get.assert_not_called()

    def test_fetch_wikidata_claims_unknown_id(self):
        # one id Wikidata doesn't know fails the whole request
        answers = [
            {"error": {"code": "no-such-entity", "id": "Q999999999999"}},
            {"entities": {"Q1": {"id": "Q1", "claims": {}}}},
        ]
        with mock.patch(
            "normdata.utils.get_json_with_retry", side_effect=answers
        ) as get:
            claims = fetch_wikidata_claims(["Q999999999999", "Q1"])
        self.assertTrue(
            get.call_args.args[0].endswith("ids=Q1&props=claims&format=json")
        )
        self.assertEqual(claims, {"Q1": {}})
        with mock.patch(
            "normdata.utils.get_json_with_retry", return_value={"error": {}}
        ):
            self.assertEqual(fetch_wikidata_claims(["Q1"]), {})
        unknown = {"error": {"code": "no-such-entity", "id": "Q999999999999"}}
        with mock.patch(
            "normdata.utils.get_json_with_retry", return_value=unknown
        ) as get:
            self.assertEqual(fetch_wikidata_claims(["Q999999999999"]), {})
        get.assert_called_once()

    def test_instance_of_without_geonames(self):
        # Café Griensteidl: restaurant and coffee house -> PMB's own type wins
        wd_entity = self.wd_entity(p31=[statement("Q11707"), statement("Q261335")])
        self.assertEqual(place_type_from_wikidata(wd_entity), self.kaffeehaus)
        self.assertIsNone(
            place_type_from_wikidata(self.wd_entity(p31=[statement("Q5")]))
        )

    def import_place(self, wd_entity, **kwargs):
        with (
            mock.patch("normdata.utils.WikiDataPlace", return_value=wd_entity),
            mock.patch("normdata.utils.fetch_image_safely"),
        ):
            return get_or_create_place_from_wikidata(
                "https://www.wikidata.org/wiki/Q1", **kwargs
            )

    def test_new_place_gets_type(self):
        place = self.import_place(
            self.wd_entity(p31=[statement("Q261335")], name="Café Central")
        )
        self.assertEqual(place.kind, self.kaffeehaus)

    def test_given_type_wins(self):
        place = self.import_place(
            self.wd_entity(p31=[statement("Q261335")]), place_type=self.theater
        )
        self.assertEqual(place.kind, self.theater)

    def test_matched_place_without_type_gets_one(self):
        gnd = "https://d-nb.info/gnd/4088381-2"
        place = Place.objects.create(name="Burgtheater")
        Uri.objects.create(uri=gnd, domain="gnd", entity=place)
        entity = self.import_place(
            self.wd_entity(p31=[statement("Q24354")], gnd_uri=gnd)
        )
        self.assertEqual(entity.pk, place.pk)
        self.assertEqual(entity.kind, self.theater)

    def test_type_set_by_hand_is_kept(self):
        gnd = "https://d-nb.info/gnd/4088381-2"
        place = Place.objects.create(name="Café Central", kind=self.restaurant)
        Uri.objects.create(uri=gnd, domain="gnd", entity=place)
        entity = self.import_place(
            self.wd_entity(p31=[statement("Q261335")], gnd_uri=gnd)
        )
        self.assertEqual(entity.kind, self.restaurant)

    def test_empty_geonames_code_falls_back_to_instance_of(self):
        wd_entity = self.wd_entity(
            p31=[statement("Q24354")], geonames_uri="https://www.geonames.org/1"
        )
        with mock.patch("normdata.utils.geonames_feature_code", return_value=""):
            self.assertEqual(place_type_from_wikidata(wd_entity), self.theater)

    def test_new_place_without_match_has_no_type(self):
        place = self.import_place(self.wd_entity(p31=[statement("Q5")]))
        self.assertIsNone(place.kind)

    def test_matched_via_geonames(self):
        gn = get_normalized_uri("https://www.geonames.org/2761369")
        place = Place.objects.create(name="Wien")
        Uri.objects.create(uri=gn, domain="geonames", entity=place)
        with mock.patch("normdata.utils.geonames_feature_code", return_value="P.PPLC"):
            entity = self.import_place(self.wd_entity(geonames_uri=gn))
        self.assertEqual(entity.pk, place.pk)
        self.assertEqual(entity.kind.name, "Hauptstadt")

    def test_import_from_geonames_url_passes_its_type(self):
        place = Place.objects.create(name="Burgtheater")
        with (
            mock.patch(
                "normdata.utils.gn_as_object", return_value={"feature code": "S.THTR"}
            ),
            mock.patch(
                "normdata.utils.geonames_to_wikidata",
                return_value={"wikidata": "https://www.wikidata.org/wiki/Q1"},
            ),
            mock.patch(
                "normdata.utils.get_or_create_place_from_wikidata", return_value=place
            ) as get_or_create,
        ):
            entity = import_from_normdata("https://www.geonames.org/1", "place")
        self.assertEqual(entity, place)
        self.assertEqual(get_or_create.call_args.kwargs["place_type"], self.theater)
