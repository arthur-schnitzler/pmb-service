import hashlib
import json

from django.conf import settings
from django.core.cache import caches
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from apis_core.apis_stats import queries, serializers
from apis_core.apis_stats.guard import run_guarded

ERRORS = {
    400: OpenApiResponse(description="Unknown or invalid parameter."),
    503: OpenApiResponse(
        description="Too many requests or query cancelled, see `Retry-After`."
    ),
}
NOT_FOUND = {404: OpenApiResponse(description="Unknown entity or type in the path.")}


def path_choice(name, choices, description):
    return OpenApiParameter(
        name,
        str,
        OpenApiParameter.PATH,
        enum=list(choices),
        description=description,
    )


class StatsView(APIView):
    """Validates the parameters and answers from the cache or the database."""

    authentication_classes = []
    permission_classes = [AllowAny]
    renderer_classes = [JSONRenderer]
    params_class = None

    def clean_params(self):
        query = self.request.query_params
        serializer = self.params_class(data=query)
        errors = {}
        for name in query:
            if name == "format":
                continue
            if name not in serializer.fields:
                allowed = ", ".join(serializer.fields)
                errors[name] = [f"Unknown parameter. Possible are: {allowed}."]
            elif len(query.getlist(name)) > 1:
                errors[name] = ["Must be given only once."]
        if errors:
            raise ValidationError(errors)
        serializer.is_valid(raise_exception=True)
        return dict(serializer.validated_data)

    def answer(self, func, *args):
        params = self.clean_params()
        raw_key = json.dumps([func.__name__, args, params], sort_keys=True)
        key = hashlib.sha256(raw_key.encode()).hexdigest()
        cache = caches["stats"]
        data = cache.get(key)
        if data is None:
            data = run_guarded(lambda: func(*args, params))
            cache.set(key, data, settings.STATS_CACHE_SECONDS)
        return Response(data)


class CountsView(StatsView):
    params_class = serializers.CountsParams

    @extend_schema(
        operation_id="count_entities",
        summary="Count persons, places, institutions, events or works",
        description=(
            "Number of entities matching all filters, optionally grouped. Example: "
            "persons born in Linz (332) in the 19th century: `person` with "
            "`related_to=332&relation_type=88&start_year_from=1801&start_year_to=1900`."
            " Many entities have no date; mention `undated` when answering."
        ),
        parameters=[
            path_choice("entity_type", queries.ENTITIES, "What to count."),
            serializers.CountsParams,
        ],
        responses={200: serializers.CountsSerializer, **ERRORS, **NOT_FOUND},
    )
    def get(self, request, entity_type):
        if entity_type not in queries.ENTITIES:
            raise NotFound(f"Possible types are: {', '.join(queries.ENTITIES)}.")
        return self.answer(queries.counts, entity_type)


class RankingsView(StatsView):
    params_class = serializers.RankingsParams

    @extend_schema(
        operation_id="rank_entities",
        summary="Entities with the most related entities",
        description=(
            "Ranks one side of a relation by the number of distinct entities on the "
            "other side. Example: persons with the most children: `personperson` with "
            "`relation_type=1109&rank=source` ('ist Elternteil von'). Symmetric "
            "relations like 'ist befreundet mit' are stored in one direction only, so "
            "a ranking of one side is incomplete for them."
        ),
        parameters=[
            path_choice(
                "relation", queries.RELATIONS, "Entity types of source and target."
            ),
            serializers.RankingsParams,
        ],
        responses={200: serializers.RankingsSerializer, **ERRORS, **NOT_FOUND},
    )
    def get(self, request, relation):
        if relation not in queries.RELATIONS:
            raise NotFound(f"Possible relations are: {', '.join(queries.RELATIONS)}.")
        return self.answer(queries.rankings, relation)


class EntityRelationsView(StatsView):
    params_class = serializers.EntityRelationsParams

    @extend_schema(
        operation_id="count_relations_of_entity",
        summary="Count the relations of one entity",
        description=(
            "Number of relations of an entity, grouped by relation type or by type or "
            "kind of the related entities. Example: did Arthur Schnitzler (2121) go to "
            "the cinema more often than to the theatre: "
            "`related_type=event&group_by=related_kind`, or one kind including its "
            "subtypes: `related_type=event&related_kind=Theateraufführung`."
        ),
        parameters=[
            OpenApiParameter(
                "entity_id",
                int,
                OpenApiParameter.PATH,
                description="PMB id of the entity.",
            ),
            serializers.EntityRelationsParams,
        ],
        responses={200: serializers.EntityRelationsSerializer, **ERRORS, **NOT_FOUND},
    )
    def get(self, request, entity_id):
        if entity_id > serializers.MAX_ID:
            raise NotFound(f"There is no entity with the id {entity_id}.")
        return self.answer(queries.entity_relations, entity_id)


class VocabularyView(StatsView):
    params_class = serializers.VocabularyParams

    @extend_schema(
        operation_id="list_vocabulary",
        summary="Find relation types, kinds and professions",
        description=(
            "Ids and (German) names that can be used as `relation_type`, `kind`, "
            "`partner_kind`, `related_kind` and `profession`."
        ),
        parameters=[serializers.VocabularyParams],
        responses={200: serializers.VocabularySerializer, **ERRORS},
    )
    def get(self, request):
        return self.answer(queries.vocabulary)
