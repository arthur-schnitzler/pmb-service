from django.urls import include, path
from drf_spectacular.views import SpectacularJSONAPIView, SpectacularSwaggerView

from apis_core.apis_stats import views

app_name = "apis_stats"

stats_patterns = [
    path("search/", views.SearchView.as_view(), name="search"),
    path("list/<str:entity_type>/", views.ListView.as_view(), name="list"),
    path("counts/<str:entity_type>/", views.CountsView.as_view(), name="counts"),
    path("rankings/<str:relation>/", views.RankingsView.as_view(), name="rankings"),
    path(
        "entities/<int:entity_id>/",
        views.EntityDetailsView.as_view(),
        name="entity_details",
    ),
    path(
        "entities/<int:entity_id>/relations/",
        views.EntityRelationsView.as_view(),
        name="entity_relations",
    ),
    path(
        "entities/<int:entity_id>/relations/list/",
        views.EntityRelationsListView.as_view(),
        name="entity_relations_list",
    ),
    path("vocabulary/", views.VocabularyView.as_view(), name="vocabulary"),
]

urlpatterns = [
    *stats_patterns,
    path(
        "schema/",
        SpectacularJSONAPIView.as_view(
            # only the stats, not the generated viewsets of the whole API
            patterns=[path("apis/api/stats/", include(stats_patterns))],
            custom_settings={
                "TITLE": "PMB statistics",
                "DESCRIPTION": (
                    "Read-only statistics about the persons, places, institutions, "
                    "events and works of the PMB and the relations between them, and "
                    "the entities and relations behind the numbers."
                ),
                "VERSION": "1.1.0",
            },
            authentication_classes=[],
        ),
        name="schema",
    ),
    path(
        "docs/",
        SpectacularSwaggerView.as_view(
            url_name="apis:apis_stats:schema",
            title="PMB statistics",
            authentication_classes=[],
        ),
        name="docs",
    ),
]
