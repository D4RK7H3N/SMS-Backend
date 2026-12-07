from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from .models import Campus
from .permissions import allowed_campus_ids
from .serializers import CampusSerializer


class CampusViewSet(viewsets.ReadOnlyModelViewSet):
    """Campuses the current user may use, with their level permissions."""

    serializer_class = CampusSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        ids = allowed_campus_ids(self.request.user)
        return (
            Campus.objects.filter(id__in=ids)
            .prefetch_related("levels")
            .order_by("name")
        )
