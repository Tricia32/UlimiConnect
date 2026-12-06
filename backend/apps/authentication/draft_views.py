"""User draft sync endpoints for multi-step forms."""

from importlib import import_module

from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from .models import UserDraft
from .serializers import UserDraftSerializer


api_utils = import_module("utils.api")


class UserDraftListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = UserDraft.objects.filter(user=request.user).order_by("-updated_at")
        data = [{"key": row.key, "updated_at": row.updated_at.isoformat()} for row in rows]
        return api_utils.data_response(data)


class UserDraftDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, key):
        row = UserDraft.objects.filter(user=request.user, key=key.strip()).first()
        if row is None:
            return api_utils.detail_response("Draft not found.", 404)
        return api_utils.data_response(UserDraftSerializer(row).data)

    def put(self, request, key):
        k = key.strip()
        payload = request.data.get("payload")
        if payload is None or not isinstance(payload, dict):
            return api_utils.detail_response("`payload` (object) is required.", 400)
        row, _created = UserDraft.objects.get_or_create(user=request.user, key=k, defaults={"payload": payload})
        row.payload = payload
        row.save(update_fields=["payload", "updated_at"])
        return api_utils.data_response(UserDraftSerializer(row).data)

    def delete(self, request, key):
        qs = UserDraft.objects.filter(user=request.user, key=key.strip())
        if not qs.exists():
            return api_utils.detail_response("Draft not found.", 404)
        qs.delete()
        return api_utils.no_content_response()

