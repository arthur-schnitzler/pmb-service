import os
from datetime import datetime
from zoneinfo import ZoneInfo

from acdh_geonames_utils.gn_client import gn_as_object
from django.conf import settings
from django.core.management.base import BaseCommand
from tqdm import tqdm

from apis_core.apis_entities.models import Place
from apis_core.apis_metainfo.models import Uri
from apis_core.apis_vocabularies.placetypes import get_place_type_for_geonames_code
from dumper.utils import write_report

BATCH_SIZE = 250


class Command(BaseCommand):
    help = "adds a place type from geonames to places with geonames uris but no type"

    def handle(self, *args, **kwargs):
        tz = ZoneInfo("Europe/Vienna")
        start_time = datetime.now(tz=tz).strftime(settings.PMB_TIME_PATTERN)
        print("start adding geoname feature codes")
        with_gn_uri = Uri.objects.filter(domain__icontains="geonames").values(
            "entity_id"
        )
        places = Place.objects.filter(kind__isnull=True, id__in=with_gn_uri)
        print(f"{places.count()} places with geonames uri and without type")
        # random order: places geonames can't answer for don't block the others
        sample = places.order_by("?").values_list("id", flat=True)[:BATCH_SIZE]
        for place in tqdm(Place.objects.filter(id__in=list(sample))):
            uri = place.uri_set.filter(domain__icontains="geonames").first()
            try:
                code = gn_as_object(uri.uri)["feature code"]
            except Exception:  # noqa
                continue
            place_type = get_place_type_for_geonames_code(code)
            if place_type:
                place.kind = place_type
                place.save()
        end_time = datetime.now(tz=tz).strftime(settings.PMB_TIME_PATTERN)
        report = [os.path.basename(__file__), start_time, end_time]
        write_report(report)
