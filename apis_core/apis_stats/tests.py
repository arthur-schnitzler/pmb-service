from unittest import mock

from django.contrib.staticfiles import finders
from django.core.cache import caches
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from drf_spectacular.validation import validate_schema

from apis_core.apis_entities.models import Event, Person, Place
from apis_core.apis_relations.models import (
    PersonEvent,
    PersonPerson,
    PersonPlace,
    PlacePlace,
)
from apis_core.apis_stats.guard import LOCK_NAMESPACE, StatsTimeout, run_guarded
from apis_core.apis_vocabularies.models import (
    EventType,
    PersonEventRelation,
    PersonPersonRelation,
    PersonPlaceRelation,
    PlacePlaceRelation,
    ProfessionType,
)

BASE = "/apis/api/stats/"


class StatsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.linz = Place.objects.create(name="Linz")
        cls.urfahr = Place.objects.create(name="Urfahr")
        part_of = PlacePlaceRelation.objects.create(name="gehört zu")
        cls.part_of = part_of
        # belong to each other: must not end in an endless recursion
        for a, b in ((cls.urfahr, cls.linz), (cls.linz, cls.urfahr)):
            PlacePlace.objects.create(
                related_placea=a, related_placeb=b, relation_type=part_of
            )

        cls.born = PersonPlaceRelation.objects.create(name="geboren in")
        cls.maybe_born = PersonPlaceRelation.objects.create(
            name="vielleicht geboren in", parent_class=cls.born
        )
        cls.lives = PersonPlaceRelation.objects.create(name="wohnhaft in")
        cls.writer = ProfessionType.objects.create(name="Schriftstellerin")
        cls.poet = ProfessionType.objects.create(
            name="Lyrikerin", parent_class=cls.writer
        )

        cls.anna = cls.person("Anna", "1801-01-01", "female")
        cls.berta = cls.person("Berta", "1900-12-31", "female")
        cls.carl = cls.person("Carl", "1901-01-01", "male")
        cls.dora = cls.person("Dora", None, "")
        cls.emil = cls.person("Emil", "1850-05-05", None)
        cls.anna.profession.add(cls.writer, cls.poet)
        cls.berta.profession.add(cls.poet)
        for person, place, relation_type in (
            (cls.anna, cls.linz, cls.born),
            (cls.anna, cls.linz, cls.born),  # duplicate, has to be counted once
            (cls.anna, cls.linz, cls.lives),
            (cls.berta, cls.linz, cls.maybe_born),
            (cls.carl, cls.linz, cls.born),
            (cls.dora, cls.linz, cls.born),
            (cls.emil, cls.urfahr, cls.born),
        ):
            PersonPlace.objects.create(
                related_person=person, related_place=place, relation_type=relation_type
            )

        cls.parent = PersonPersonRelation.objects.create(
            name="ist Elternteil von", name_reverse="ist Kind von"
        )
        cls.child = PersonPersonRelation.objects.create(
            name="ist Kind von", canonical_inverse=cls.parent
        )
        for parent, child in (
            (cls.anna, cls.berta),
            (cls.anna, cls.carl),
            (cls.emil, cls.berta),
            (cls.berta, cls.dora),
        ):
            PersonPerson.objects.create(
                related_persona=parent, related_personb=child, relation_type=cls.parent
            )

        cls.theatre = EventType.objects.create(name="Theateraufführung")
        cls.premiere = EventType.objects.create(
            name="Theaterpremiere", parent_class=cls.theatre
        )
        cls.cinema = EventType.objects.create(name="Filmvorführung")
        attends = PersonEventRelation.objects.create(name="teilnehmend")
        for i, kind in enumerate(
            (cls.theatre, cls.theatre, cls.premiere, cls.cinema, None)
        ):
            event = Event.objects.create(name=f"Event {i}", kind=kind)
            PersonEvent.objects.create(
                related_person=cls.anna,
                related_event=event,
                relation_type=attends,
                start_date_written=f"{1890 + i}",
            )

    @staticmethod
    def person(name, birth, gender):
        return Person.objects.create(name=name, start_date_written=birth, gender=gender)

    def setUp(self):
        caches["stats"].clear()

    def get(self, path, status=200, **params):
        response = self.client.get(BASE + path, params)
        self.assertEqual(response.status_code, status, response.content)
        return response.json()

    # counts

    def test_born_in_linz_in_the_19th_century(self):
        params = {
            "related_to": self.linz.pk,
            "relation_type": self.born.pk,
            "start_year_from": 1801,
            "start_year_to": 1900,
        }
        data = self.get("counts/person/", **params)
        self.assertEqual((data["total"], data["undated"]), (2, 1))
        self.assertEqual(data["filters"]["related_to"]["label"], str(self.linz))
        data = self.get("counts/person/", include_subtypes="false", **params)
        self.assertEqual(data["total"], 1)
        with override_settings(PL_A_PART_OF=[self.part_of.pk]):
            data = self.get("counts/person/", include_subplaces="true", **params)
        self.assertEqual(data["total"], 3)
        self.assertEqual(data["filters"]["places"], 2)

    def test_types_by_name(self):
        data = self.get(
            "counts/person/", related_to=self.linz.pk, relation_type="GEBOREN in"
        )
        self.assertEqual(data["total"], 4)

    def test_role_within_one_entity_type(self):
        for role, total in (("source", 1), ("target", 2), (None, 3)):
            params = {"related_to_role": role} if role else {}
            data = self.get("counts/person/", related_to=self.berta.pk, **params)
            self.assertEqual(data["total"], total, role)

    def test_person_filters(self):
        for params, total in (
            ({"gender": "female"}, 2),
            ({"gender": "unknown"}, 2),
            ({"profession": "Schriftstellerin"}, 2),
            ({"profession": self.writer.pk, "include_subtypes": "false"}, 1),
        ):
            self.assertEqual(self.get("counts/person/", **params)["total"], total)

    def test_groups(self):
        def groups(entity_type, group_by, **params):
            data = self.get(f"counts/{entity_type}/", group_by=group_by, **params)
            return {x["label"]: x["count"] for x in data["results"]}

        self.assertEqual(
            groups("person", "gender"), {"female": 2, "unknown": 2, "male": 1}
        )
        self.assertEqual(
            groups("person", "profession"),
            {"unknown": 3, "Lyrikerin": 2, "Schriftstellerin": 1},
        )
        self.assertEqual(
            groups("person", "start_century"), {"1801-1900": 3, "1901-2000": 1}
        )
        self.assertEqual(
            groups("person", "start_decade", start_year_from=1900),
            {"1900-1909": 2},
        )
        self.assertEqual(
            groups("person", "start_year", start_year_to=1850), {"1801": 1, "1850": 1}
        )
        self.assertEqual(
            groups("event", "kind", kind="Theateraufführung"),
            {"Theateraufführung": 2, "Theaterpremiere": 1},
        )
        data = self.get("counts/person/", group_by="start_year")
        self.assertEqual(data["undated"], 1)

    # rankings

    def test_most_children(self):
        data = self.get("rankings/personperson/", relation_type=self.parent.pk, limit=1)
        self.assertEqual(data["results"][0]["entity"]["id"], self.anna.pk)
        self.assertEqual(data["results"][0]["partners"], 2)
        self.assertEqual((data["total"], data["truncated"]), (3, True))
        data = self.get("rankings/personperson/", rank="target")
        self.assertEqual(data["results"][0]["entity"]["id"], self.berta.pk)

    def test_ranking_counts_distinct_partners(self):
        data = self.get("rankings/personplace/", rank="target")
        first = data["results"][0]
        self.assertEqual((first["partners"], first["relations"]), (4, 6))

    def test_ranking_filters(self):
        data = self.get(
            "rankings/personevent/", partner_kind="Theateraufführung", year_from=1891
        )
        self.assertEqual(data["results"][0]["partners"], 2)

    # relations of one entity

    def test_cinema_or_theatre(self):
        path = f"entities/{self.anna.pk}/relations/"
        data = self.get(path, related_type="event", group_by="related_kind")
        self.assertEqual(
            {x["label"]: x["relations"] for x in data["results"]},
            {
                "Theateraufführung": 2,
                "Theaterpremiere": 1,
                "Filmvorführung": 1,
                "unknown": 1,
            },
        )
        data = self.get(path, related_kind="Theateraufführung")
        self.assertEqual(data["total"], 3)
        self.assertEqual(self.get(path, year_from=1891, year_to=1892)["total"], 2)

    def test_directions(self):
        data = self.get(f"entities/{self.berta.pk}/relations/", related_type="person")
        self.assertEqual(
            [(x["label"], x["relations"]) for x in data["results"]],
            [("ist Kind von", 2), ("ist Elternteil von", 1)],
        )
        self.assertEqual(data["entities"], 3)

    def test_related_types(self):
        path = f"entities/{self.anna.pk}/relations/"
        data = self.get(path, group_by="related_type")
        self.assertEqual(
            {x["label"]: (x["relations"], x["entities"]) for x in data["results"]},
            {"event": (5, 5), "place": (3, 1), "person": (2, 2)},
        )
        data = self.get(path, group_by="related_kind", related_type="person")
        self.assertEqual(data["results"][0]["label"], "person")

    def test_same_type_with_kind(self):
        data = self.get(f"entities/{self.linz.pk}/relations/", group_by="related_kind")
        places = next(x for x in data["results"] if x["related_type"] == "place")
        self.assertEqual((places["relations"], places["entities"]), (2, 1))

    # vocabulary

    def test_vocabulary(self):
        data = self.get("vocabulary/", type="personperson", q="kind")
        self.assertEqual(data["total"], 2)
        deprecated = next(x for x in data["results"] if x["id"] == self.child.pk)
        self.assertEqual(deprecated["deprecated_use_inverse"], self.parent.pk)
        data = self.get("vocabulary/", type="event", limit=1)
        self.assertEqual((data["total"], data["truncated"]), (3, True))

    # validation

    def test_bad_requests(self):
        anna = f"entities/{self.anna.pk}/relations/"
        for path, params, error in (
            ("counts/person/", {"hansi": 1}, "hansi"),
            ("counts/person/", {"gender": ["male", "female"]}, "gender"),
            ("counts/person/", {"kind": 1}, "kind"),
            ("counts/place/", {"gender": "male"}, "gender"),
            ("counts/person/", {"profession": "hansi"}, "profession"),
            ("counts/person/", {"relation_type": self.born.pk}, "relation_type"),
            ("counts/person/", {"related_to": 999999}, "related_to"),
            ("counts/person/", {"related_to": 10**30}, "related_to"),
            (
                "counts/person/",
                {"related_to": self.linz.pk, "related_to_role": "source"},
                "related_to_role",
            ),
            (
                "counts/person/",
                {"related_to": self.anna.pk, "include_subplaces": "true"},
                "include_subplaces",
            ),
            (
                "counts/person/",
                {"start_year_from": 1900, "start_year_to": 1800},
                "start_year_from",
            ),
            ("counts/person/", {"start_year_from": 0}, "start_year_from"),
            ("counts/person/", {"group_by": "kind"}, "group_by"),
            ("counts/event/", {"group_by": "gender"}, "group_by"),
            ("counts/person/", {"limit": 101}, "limit"),
            ("rankings/personplace/", {"partner_kind": "hansi"}, "partner_kind"),
            ("rankings/personperson/", {"partner_kind": 1}, "partner_kind"),
            # deprecated: would silently find nothing
            (
                "rankings/personperson/",
                {"relation_type": self.child.pk},
                "relation_type",
            ),
            (anna, {"relation_type": "hansi"}, "relation_type"),
            (anna, {"related_kind": "hansi"}, "related_kind"),
            ("vocabulary/", {}, "type"),
        ):
            with self.subTest(path=path, params=params):
                self.assertIn(error, self.get(path, 400, **params))

    def test_not_found(self):
        for path in (
            "counts/hansi/",
            "rankings/placeperson/",
            "entities/999999/relations/",
            f"entities/{10**30}/relations/",
        ):
            self.get(path, 404)

    def test_read_only(self):
        self.assertEqual(self.client.post(f"{BASE}counts/person/").status_code, 405)

    # performance

    def test_number_of_queries_does_not_depend_on_results(self):
        for path in ("rankings/personplace/", f"entities/{self.anna.pk}/relations/"):
            numbers = []
            for limit in (1, 100):
                with CaptureQueriesContext(connection) as queries:
                    self.get(path, limit=limit)
                numbers.append(len(queries))
            self.assertEqual(numbers[0], numbers[1], path)

    def test_cache(self):
        self.get("counts/person/", gender="male")
        with self.assertNumQueries(0):
            # same request, the default is given explicitly
            self.get("counts/person/", limit=20, gender="male")

    def test_busy(self):
        # Taken before the first request: a request of the test client keeps its
        # slot until the transaction of the test ends.
        other = connection.copy()
        self.addCleanup(other.close)
        with other.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s, 0)", [LOCK_NAMESPACE])
            self.assertTrue(cursor.fetchone()[0])
            with override_settings(STATS_MAX_CONCURRENT=1):
                response = self.client.get(f"{BASE}counts/person/")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response["Retry-After"], "5")
            # the error is not cached and the next slot is free
            with override_settings(STATS_MAX_CONCURRENT=2):
                self.get("counts/person/")

    @override_settings(STATS_TIMEOUT_MS=50)
    def test_timeout(self):
        def execute(sql):
            with connection.cursor() as cursor:
                cursor.execute(sql)

        with self.assertRaises(StatsTimeout):
            run_guarded(lambda: execute("SELECT pg_sleep(5)"))

        def many_short_queries():
            for _ in range(100):
                execute("SELECT pg_sleep(0.02)")

        with self.assertRaises(StatsTimeout):
            run_guarded(many_short_queries)
        with mock.patch(
            "apis_core.apis_stats.queries.counts",
            side_effect=lambda *args: execute("SELECT pg_sleep(5)"),
            __name__="counts",
        ):
            self.get("counts/person/", 503)

    # schema

    def test_docs(self):
        response = self.client.get(f"{BASE}docs/")
        self.assertContains(response, f"{BASE}schema/")
        # assets are served by the PMB, not by a CDN
        self.assertNotContains(response, "cdn")
        for name in ("swagger-ui.css", "swagger-ui-bundle.js"):
            path = f"drf_spectacular_sidecar/swagger-ui-dist/{name}"
            self.assertContains(response, path)
            self.assertIsNotNone(finders.find(path))

    def test_docs_are_linked(self):
        for name in ("dumper:home", "dumper:export"):
            self.assertContains(self.client.get(reverse(name)), f"{BASE}docs/")

    def test_schema(self):
        schema = self.get("schema/")
        validate_schema(schema)
        self.assertEqual(
            set(schema["paths"]),
            {
                f"{BASE}counts/{{entity_type}}/",
                f"{BASE}rankings/{{relation}}/",
                f"{BASE}entities/{{entity_id}}/relations/",
                f"{BASE}vocabulary/",
            },
        )
        operation = schema["paths"][f"{BASE}counts/{{entity_type}}/"]["get"]
        self.assertIn("include_subplaces", [x["name"] for x in operation["parameters"]])
