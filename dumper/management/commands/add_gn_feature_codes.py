import os
from datetime import datetime
from zoneinfo import ZoneInfo

from AcdhArcheAssets.uri_norm_rules import get_norm_id
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import Q
from icecream import ic
from tqdm import tqdm

from apis_core.apis_entities.models import Place
from apis_core.apis_metainfo.models import Uri
from dumper.utils import write_report
from normdata.utils import fetch_wikidata_claims, place_type_from_claims

BATCH_SIZE = 250


def add_place_types(batch_size=BATCH_SIZE):
    """Gives up to ``batch_size`` places without type but with a GeoNames or
    Wikidata URI a type (#607): from the GeoNames feature code, otherwise
    from the Wikidata "instance of" (P31) values. Returns how many got one."""
    with_uri = Uri.objects.filter(
        Q(domain__icontains="geonames") | Q(domain__icontains="wikidata")
    ).values("entity_id")
    places = Place.objects.filter(kind__isnull=True, id__in=with_uri)
    print(f"{places.count()} places with geonames or wikidata uri and without type")
    # random order: places nothing can be found for don't block the others
    sample = list(places.order_by("?").values_list("id", flat=True)[:batch_size])
    geonames_uris, wikidata_ids = {}, {}
    uris = Uri.objects.filter(entity_id__in=sample).order_by("id")
    for entity_id, domain, uri in uris.values_list("entity_id", "domain", "uri"):
        if not uri:
            continue
        if "geonames" in domain:
            geonames_uris.setdefault(entity_id, uri)
        elif "wikidata" in domain:
            wikidata_ids.setdefault(entity_id, get_norm_id(uri))
    try:
        claims = fetch_wikidata_claims(wikidata_ids.values())
    except Exception as e:
        ic(e)
        claims = {}
    typed = 0
    for place in tqdm(Place.objects.filter(id__in=sample)):
        place_claims = claims.get(wikidata_ids.get(place.id), {})
        geonames_uri = geonames_uris.get(place.id)
        if not (geonames_uri or place_claims):
            continue
        place_type = place_type_from_claims(place_claims, geonames_uri)
        if place_type:
            place.kind = place_type
            place.save()
            typed += 1
    print(f"{typed} places got a type")
    return typed


class Command(BaseCommand):
    help = (
        "adds a place type to places without one: from geonames, "
        "otherwise from the 'instance of' values in wikidata"
    )

    def handle(self, *args, **kwargs):
        tz = ZoneInfo("Europe/Vienna")
        start_time = datetime.now(tz=tz).strftime(settings.PMB_TIME_PATTERN)
        print("start adding place types")
        add_place_types()
        end_time = datetime.now(tz=tz).strftime(settings.PMB_TIME_PATTERN)
        report = [os.path.basename(__file__), start_time, end_time]
        write_report(report)
