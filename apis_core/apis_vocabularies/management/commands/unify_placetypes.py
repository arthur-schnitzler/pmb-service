"""Merges the place types into one German vocabulary (#607).

GeoNames codes ("S.THTR"), the former PMB vocabulary ("Theater (K.THE)")
and free terms ("Theater") become one type "Theater" with the GeoNames
feature code S.THTR and the Wikidata id Q24354. Places are moved to the
surviving type. Types no place uses are deleted. The rules are in ``apis_vocabularies.placetypes``.

Examples:

    # dry run, write what would happen to a csv file
    python manage.py unify_placetypes --csv placetypes.csv

    # write the changes
    python manage.py unify_placetypes --apply --csv placetypes.csv
"""

import csv

from django.core.management.base import BaseCommand

from apis_core.apis_vocabularies import placetypes

CSV_FIELDS = [
    "action",
    "type_id",
    "old_name",
    "new_name",
    "geonames_code",
    "wikidata_id",
    "merged_into",
    "places",
]


class Command(BaseCommand):
    help = (
        "Merges the place types into one German vocabulary with GeoNames "
        "feature codes and Wikidata ids. Dry run unless --apply is given."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Write changes. Without it, nothing is changed in the database.",
        )
        parser.add_argument("--csv", help="Write a log of all (planned) changes.")

    def handle(self, *args, **options):
        rows = placetypes.plan()
        if options["apply"]:
            placetypes.apply(rows)
        self.write_csv(options.get("csv"), rows)
        summary = {}
        for row in rows:
            count, places = summary.get(row["action"], (0, 0))
            summary[row["action"]] = (count + 1, places + row["places"])
        mode = "applied" if options["apply"] else "dry run, nothing changed"
        self.stdout.write(f"{mode}, {len(rows)} place types")
        for action, (count, places) in sorted(summary.items()):
            self.stdout.write(f"  {count:6} types {places:8} places  {action}")

    def write_csv(self, path, rows):
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        self.stdout.write(f"log written to {path}")
