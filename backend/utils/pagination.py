"""
Custom cursor-based pagination for the Ulimi Connect API.
"""
from rest_framework.pagination import CursorPagination as DRFCursorPagination


class CursorPagination(DRFCursorPagination):
    """
    Cursor pagination with sensible defaults for large data volumes.

    Orders by ``-created_at`` (newest first) and returns 50 items per page.
    The cursor is opaque, making it safe for large datasets without
    offset-based performance degradation.
    """

    page_size = 50
    ordering = "-created_at"
    page_size_query_param = "page_size"
    max_page_size = 200
    cursor_query_param = "cursor"


class UlimiConnectCursorPagination(CursorPagination):
    """Named pagination class used by REST_FRAMEWORK defaults."""

