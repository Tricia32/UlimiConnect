from django.urls import path

from . import draft_views

urlpatterns = [
    path("", draft_views.UserDraftListView.as_view(), name="draft-list"),
    path("<path:key>/", draft_views.UserDraftDetailView.as_view(), name="draft-detail"),
]
