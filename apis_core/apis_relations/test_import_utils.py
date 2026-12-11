from contextlib import redirect_stdout
from io import StringIO

from django.test import TestCase

from apis_core.apis_entities.models import Event, Institution, Person, Place, Work
from apis_core.apis_metainfo.models import Uri
from apis_core.apis_relations.models import (
    EventWork,
    InstitutionEvent,
    PersonEvent,
    PlaceEvent,
)
from apis_core.apis_vocabularies.models import (
    EventWorkRelation,
    InstitutionEventRelation,
    PersonEventRelation,
    PlaceEventRelation,
)
from apis_core.import_utils import (
    add_event_institution_relations,
    add_event_person_relations,
    add_event_place_relations,
    add_event_work_relations,
)


class EventRelationImportTests(TestCase):
    def test_imports_ids_uris_dates_and_duplicates(self):
        event = Event.objects.create(name="Event")
        cases = (
            (
                Person,
                PersonEvent,
                PersonEventRelation,
                add_event_person_relations,
                "related_person",
            ),
            (
                Work,
                EventWork,
                EventWorkRelation,
                add_event_work_relations,
                "related_work",
            ),
            (
                Place,
                PlaceEvent,
                PlaceEventRelation,
                add_event_place_relations,
                "related_place",
            ),
            (
                Institution,
                InstitutionEvent,
                InstitutionEventRelation,
                add_event_institution_relations,
                "related_institution",
            ),
        )
        for entity_model, relation_model, type_model, importer, field in cases:
            with self.subTest(entity=entity_model.__name__):
                by_id = entity_model.objects.create(name="By ID")
                by_uri = entity_model.objects.create(name="By URI")
                relation_type = type_model.objects.create(name="Related")
                uri = f"https://example.org/{entity_model.__name__}/{by_uri.pk}"
                Uri.objects.create(uri=uri, entity=by_uri)
                value = f"r{relation_type.pk}:{by_id.pk}|r{relation_type.pk}:{uri}{{1928-03-19}}"

                importer(event, value)
                importer(event, value)

                self.assertEqual(relation_model.objects.count(), 2)
                plain = relation_model.objects.get(**{field: by_id})
                dated = relation_model.objects.get(**{field: by_uri})
                self.assertEqual(plain.related_event, event)
                self.assertEqual(plain.relation_type, relation_type)
                self.assertEqual(plain.start_date_written, "")
                self.assertEqual(plain.end_date_written, "")
                self.assertEqual(dated.related_event, event)
                self.assertEqual(dated.relation_type, relation_type)
                self.assertEqual(dated.start_date_written, "1928-03-19")
                self.assertEqual(dated.end_date_written, "1928-03-19")

    def test_legacy_id_and_missing_uri(self):
        event = Event.objects.create(name="Event")
        work = Work.objects.create(name="Work")
        relation_type = EventWorkRelation.objects.create(name="Related")
        Uri.objects.create(
            uri="https://pmb.acdh.oeaw.ac.at/entity/999999999/", entity=work
        )
        missing = "https://example.org/missing"
        value = f"r{relation_type.pk}:{missing}|r{relation_type.pk}:999999999"

        output = StringIO()
        with redirect_stdout(output):
            add_event_work_relations(event, value)

        self.assertIn(f"{missing} does not exist", output.getvalue())
        self.assertEqual(EventWork.objects.get().related_work, work)
