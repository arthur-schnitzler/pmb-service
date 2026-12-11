import os
import tempfile
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from apis_core.apis_entities.list_view_person import PersonListFilter
from apis_core.apis_entities.models import Person, Place
from apis_core.apis_metainfo.birth_death import (
    ASK_HUMAN,
    DATED,
    DIFFERENT_PLACES,
    LIFESPAN,
    NO_LIFESPAN,
    NO_MATCH,
    OTHER_YEAR,
    PRECISE,
    RESOLVED,
    SAME,
    SEVERAL_PRECISE,
    duplicate_person_ids,
    resolve_person,
)
from apis_core.apis_metainfo.models import Collection, MergeLog
from apis_core.apis_relations.models import PersonPlace
from apis_core.apis_vocabularies.models import PersonPlaceRelation


class BirthDeathTestCase(TestCase):
    def setUp(self):
        self.born = PersonPlaceRelation.objects.create(name="geboren in")
        self.died = PersonPlaceRelation.objects.create(name="gestorben in")
        self.maybe_born = PersonPlaceRelation.objects.create(
            name="vielleicht geboren in", parent_class=self.born
        )
        overrides = self.settings(BIRTH_REL=[self.born.pk], DEATH_REL=[self.died.pk])
        overrides.enable()
        self.addCleanup(overrides.disable)
        self.wien = Place.objects.create(name="Wien")
        self.prag = Place.objects.create(name="Prag")
        self.person = Person.objects.create(
            name="Schnitzler",
            first_name="Arthur",
            start_date_written="1862-05-15",
            end_date_written="1931-10-21",
        )

    def rel(self, person=None, place=None, rel_type=None, date=None, **kwargs):
        return PersonPlace.objects.create(
            related_person=person or self.person,
            related_place=place or self.wien,
            relation_type=rel_type or self.born,
            start_date_written=date,
            **kwargs,
        )

    def births(self, person=None):
        return list(
            PersonPlace.objects.filter(
                related_person=person or self.person, relation_type=self.born
            ).order_by("pk")
        )

    def assert_row(self, rows, action, reason):
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["action"], action)
        self.assertEqual(rows[0]["reason"], reason)


class ResolvePersonTestCase(BirthDeathTestCase):
    def test_dated_beats_undated(self):
        undated = self.rel(notes="aus Merge", references="Ref A")
        dated = self.rel(date="1862-05-15")
        collection = Collection.objects.create(name="Projekt")
        undated.collection.add(collection)
        self.assert_row(resolve_person(self.person), RESOLVED, DATED)
        self.assertEqual(self.births(), [dated])
        dated.refresh_from_db()
        self.assertEqual(dated.notes, "aus Merge")
        self.assertEqual(dated.references, "Ref A")
        self.assertEqual(list(dated.collection.all()), [collection])

    def test_dated_beats_undated_even_if_not_lifespan(self):
        # the only dated relation is kept, its date is not checked
        self.rel()
        dated = self.rel(date="1863")
        self.assert_row(resolve_person(self.person), RESOLVED, DATED)
        self.assertEqual(self.births(), [dated])

    def test_lifespan_decides(self):
        self.rel(date="1862")
        matching = self.rel(date="1862-05-15")
        self.rel()
        self.assert_row(resolve_person(self.person), RESOLVED, LIFESPAN)
        self.assertEqual(self.births(), [matching])

    def test_lifespan_must_match_exactly(self):
        self.rel(date="1862")
        self.rel(date="1862-05-16")
        self.assert_row(resolve_person(self.person), ASK_HUMAN, NO_MATCH)
        self.assertEqual(len(self.births()), 2)

    def test_no_lifespan(self):
        person = Person.objects.create(name="Unbekannt")
        self.rel(person=person, date="1862")
        self.rel(person=person, date="1863")
        self.assert_row(resolve_person(person), ASK_HUMAN, NO_LIFESPAN)
        self.assertEqual(len(self.births(person)), 2)

    def test_different_places(self):
        self.rel()
        self.rel(place=self.prag, date="1862-05-15")
        self.assert_row(resolve_person(self.person), ASK_HUMAN, DIFFERENT_PLACES)
        self.assertEqual(len(self.births()), 2)

    def test_identical_duplicates(self):
        first = self.rel(date="1862-05-15")
        self.rel(date="1862-05-15")
        self.assert_row(resolve_person(self.person), RESOLVED, SAME)
        self.assertEqual(self.births(), [first])

    def test_end_date_is_ignored(self):
        self.rel(date="1862-05-15", end_date_written="1862-12-31")
        clean = self.rel(date="1862-05-15", end_date_written="1862-05-15")
        self.rel(date="1862-05-15", end_date_written="1863")
        self.assert_row(resolve_person(self.person), RESOLVED, SAME)
        self.assertEqual(self.births(), [clean])

    def test_other_year_asks_human(self):
        self.rel(date="1862-05-15")
        self.rel(date="1863")
        self.assert_row(resolve_person(self.person), ASK_HUMAN, OTHER_YEAR)
        self.assertEqual(len(self.births()), 2)

    def year_only_person(self, life_date):
        return Person.objects.create(name="Öhler", start_date_written=life_date)

    def test_precise_date_wins_over_year(self):
        person = self.year_only_person("1877")
        self.rel(person=person, date="1877")
        precise = self.rel(person=person, date="1877-06-13")
        self.assert_row(resolve_person(person), RESOLVED, PRECISE)
        self.assertEqual(self.births(person), [precise])

    def test_january_first_is_a_placeholder(self):
        person = self.year_only_person("1866")
        year = self.rel(person=person, date="1866")
        self.rel(person=person, date="1866-01-01")
        self.assert_row(resolve_person(person), RESOLVED, LIFESPAN)
        self.assertEqual(self.births(person), [year])

    def test_precise_date_must_be_within_life_date(self):
        person = self.year_only_person("1877-06")
        month = self.rel(person=person, date="1877-06")
        self.rel(person=person, date="1877-08-01")
        self.assert_row(resolve_person(person), RESOLVED, LIFESPAN)
        self.assertEqual(self.births(person), [month])

    def test_several_precise_dates(self):
        person = self.year_only_person("1877")
        self.rel(person=person, date="1877-06-13")
        self.rel(person=person, date="1877-06-14")
        self.assert_row(resolve_person(person), ASK_HUMAN, SEVERAL_PRECISE)

    def test_old_date_formats(self):
        person = self.year_only_person("1430?<1430-01-01>")
        self.rel(person=person, date="um 1430")
        matching = self.rel(person=person, date="1430?<1430-01-01>")
        self.assert_row(resolve_person(person), RESOLVED, LIFESPAN)
        self.assertEqual(self.births(person), [matching])

    def test_death_compares_with_end_date(self):
        self.rel(rel_type=self.died, date="1931")
        matching = self.rel(rel_type=self.died, date="1931-10-21")
        rows = resolve_person(self.person)
        self.assert_row(rows, RESOLVED, LIFESPAN)
        self.assertEqual(rows[0]["kind"], "gestorben")
        self.assertEqual(
            list(PersonPlace.objects.filter(relation_type=self.died)), [matching]
        )

    def test_subtypes_and_single_relations_are_ignored(self):
        self.rel()
        self.rel(rel_type=self.maybe_born)
        self.rel(rel_type=self.maybe_born, place=self.prag)
        self.rel(rel_type=self.died)
        self.assertEqual(resolve_person(self.person), [])
        self.assertEqual(PersonPlace.objects.count(), 4)
        self.assertEqual(duplicate_person_ids(), set())

    def test_dry_run(self):
        self.rel()
        self.rel(date="1862-05-15")
        self.assert_row(resolve_person(self.person, apply=False), RESOLVED, DATED)
        self.assertEqual(len(self.births()), 2)


class CommandAndFilterTestCase(BirthDeathTestCase):
    def setUp(self):
        super().setUp()
        self.rel()
        self.dated = self.rel(date="1862-05-15")
        self.other = Person.objects.create(name="Beer-Hofmann", first_name="Richard")
        self.rel(person=self.other)
        self.rel(person=self.other, place=self.prag)
        Person.objects.create(name="Bahr", first_name="Hermann")

    def call(self, *args):
        out = StringIO()
        handle, path = tempfile.mkstemp(suffix=".csv")
        os.close(handle)
        self.addCleanup(os.remove, path)
        call_command("dedupe_birth_death_places", "--csv", path, *args, stdout=out)
        with open(path, encoding="utf-8") as f:
            return out.getvalue(), f.read()

    def test_filter(self):
        self.assertEqual(duplicate_person_ids(), {self.person.pk, self.other.pk})
        qs = Person.objects.all()
        found = PersonListFilter({"duplicate_birth_death_place": "true"}, queryset=qs)
        self.assertEqual(set(found.qs), {self.person, self.other})
        rest = PersonListFilter({"duplicate_birth_death_place": "false"}, queryset=qs)
        self.assertEqual([p.name for p in rest.qs], ["Bahr"])

    def test_dry_run(self):
        out, log = self.call()
        self.assertIn("dry run", out)
        self.assertIn(f"{RESOLVED}: {DATED}", out)
        self.assertIn(f"{ASK_HUMAN}: {DIFFERENT_PLACES}", out)
        self.assertIn("Beer-Hofmann", log)
        self.assertEqual(len(self.births()), 2)

    def test_without_csv(self):
        out = StringIO()
        call_command("dedupe_birth_death_places", stdout=out)
        self.assertNotIn("log written", out.getvalue())
        self.assertIn("2 persons", out.getvalue())

    def test_apply(self):
        out, _ = self.call("--apply")
        self.assertIn("applied", out)
        self.assertEqual(self.births(), [self.dated])
        self.assertEqual(len(self.births(self.other)), 2)
        self.assertEqual(duplicate_person_ids(), {self.other.pk})


class MergeTestCase(BirthDeathTestCase):
    def setUp(self):
        super().setUp()
        self.source = Person.objects.create(
            name="Schnitzler", first_name="A.", start_date_written="1862-05-15"
        )
        self.source_pk = self.source.pk

    def merge(self):
        self.person.merge_with(self.source_pk)
        return MergeLog.objects.get(source_pk=self.source_pk)

    def test_merge_keeps_dated_relation_of_source(self):
        own = self.rel()
        moved = self.rel(person=self.source, date="1862-05-15")
        log = self.merge()
        self.assertEqual(self.births(), [moved])
        self.assertEqual(log.undo(), [])
        self.assertEqual(self.births(), [own])
        self.assertEqual(self.births(self.source), [moved])

    def test_merge_keeps_dated_relation_of_target(self):
        own = self.rel(date="1862-05-15", notes="Ziel")
        moved = self.rel(person=self.source, notes="Quelle")
        log = self.merge()
        self.assertEqual(self.births(), [own])
        own.refresh_from_db()
        self.assertEqual(own.notes, "Ziel Quelle")
        self.assertEqual(log.undo(), [])
        own.refresh_from_db()
        self.assertEqual(own.notes, "Ziel")
        self.assertEqual(self.births(), [own])
        self.assertEqual(self.births(self.source), [moved])

    def test_undo_after_chained_absorption(self):
        # own absorbs the identical `identical` while moving, then is itself
        # dropped in favour of the dated relation
        own = self.rel()
        identical = self.rel(person=self.source)
        collection = Collection.objects.create(name="Projekt")
        identical.collection.add(collection)
        dated = self.rel(person=self.source, date="1862-05-15")
        log = self.merge()
        self.assertEqual(self.births(), [dated])
        self.assertEqual(list(dated.collection.all()), [collection])
        self.assertEqual(log.undo(), [])
        self.assertEqual(self.births(), [own])
        self.assertEqual(self.births(self.source), [identical, dated])
        self.assertEqual(own.collection.count(), 0)
        self.assertEqual(dated.collection.count(), 0)
        self.assertEqual(list(identical.collection.all()), [collection])

    def merge_view(self, entity, target, source):
        user = User.objects.create_user(username="merger", password="pw")
        client = Client()
        client.force_login(user)
        url = reverse(
            "apis:apis_entities:merge_view",
            kwargs={"entity": entity, "ent_merge_pk": source.pk},
        )
        return client.post(url, {"entity": target.pk}, follow=True)

    def test_merge_view_leaves_unclear_cases_and_warns(self):
        self.rel()
        self.rel(person=self.source, place=self.prag)
        response = self.merge_view("person", self.person, self.source)
        self.assertFalse(Person.objects.filter(pk=self.source_pk).exists())
        self.assertEqual(len(self.births()), 2)
        self.assertContains(response, "bitte von Hand bereinigen")

    def test_merge_view_resolves_without_warning(self):
        self.rel()
        moved = self.rel(person=self.source, date="1862-05-15")
        response = self.merge_view("person", self.person, self.source)
        self.assertEqual(self.births(), [moved])
        self.assertNotContains(response, "bitte von Hand bereinigen")

    def test_merge_view_other_entities(self):
        source = Place.objects.create(name="Wien (Duplikat)")
        self.merge_view("place", self.wien, source)
        self.assertFalse(Place.objects.filter(pk=source.pk).exists())
