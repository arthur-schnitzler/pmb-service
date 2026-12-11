"""Resolves duplicate places of birth (88) and death (89) of persons (#198).

The rules are described in ``apis_core.apis_metainfo.birth_death``. Cases
that need a human decision are only listed (action ``ask_human``); find them
in the person list with the filter "Mehrere Geburts- oder Sterbeorte".

Examples:

    # dry run, write what would happen to a csv file
    python manage.py dedupe_birth_death_places --csv out.csv

    # resolve the clear cases
    python manage.py dedupe_birth_death_places --apply --csv out.csv
"""

import csv

from django.core.management.base import BaseCommand
from django.db import transaction

from apis_core.apis_entities.models import Person
from apis_core.apis_metainfo.birth_death import duplicate_person_ids, resolve_person

CSV_FIELDS = [
    "action",
    "person_id",
    "person",
    "kind",
    "life_date",
    "reason",
    "kept",
    "dropped",
    "relations",
]


class Command(BaseCommand):
    help = (
        "Resolves duplicate places of birth and death of persons. "
        "Dry run unless --apply is given."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Write changes. Without it, nothing is changed in the database.",
        )
        parser.add_argument("--csv", help="Write a log of all (planned) changes.")

    def handle(self, *args, **options):
        apply = options["apply"]
        rows = []
        persons = Person.objects.filter(pk__in=duplicate_person_ids()).order_by("pk")
        for person in persons.iterator():
            with transaction.atomic():
                rows += resolve_person(person, apply=apply)
        self.write_csv(options.get("csv"), rows)
        summary = {}
        for row in rows:
            key = f"{row['action']}: {row['reason']}"
            summary[key] = summary.get(key, 0) + 1
        mode = "applied" if apply else "dry run, nothing changed"
        self.stdout.write(f"{mode}, {persons.count()} persons")
        for key, count in sorted(summary.items()):
            self.stdout.write(f"  {count:6}  {key}")

    def write_csv(self, path, rows):
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        self.stdout.write(f"log written to {path}")
