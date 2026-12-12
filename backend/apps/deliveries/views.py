from django.core.cache import cache
from django.utils import timezone
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import Delivery, DeliveryDocument
from .serializers import DeliverySerializer, DocumentSerializer, DriverFixSerializer


def visible_deliveries(user):
    if user.role == 'system_admin' or user.is_superuser:
        return Delivery.objects.all()
    if user.role == 'driver':
        return Delivery.objects.filter(driver=user)
    return Delivery.objects.filter(farmer__user=user)


class DeliveryList(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DeliverySerializer
    pagination_class = None

    def get_queryset(self):
        return visible_deliveries(self.request.user).select_related('driver').prefetch_related('documents')

    def perform_create(self, serializer):
        user = self.request.user
        farmer = getattr(user, 'farmer_profile', None)
        if user.role not in ('farmer', 'farmer_cooperative_leader') or not farmer or not farmer.is_verified:
            raise PermissionDenied('A verified farmer account is required.')
        serializer.save(farmer=farmer)


class DeliveryDetail(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DeliverySerializer

    def get_queryset(self):
        return visible_deliveries(self.request.user).select_related('driver').prefetch_related('documents')


class DeliveryStatus(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        delivery = get_object_or_404(visible_deliveries(request.user), pk=pk)
        transitions = {'ASSIGNED': 'COLLECTED', 'COLLECTED': 'IN_TRANSIT', 'IN_TRANSIT': 'DELIVERED'}
        target = request.data.get('status')
        if request.user.role != 'driver' or delivery.driver_id != request.user.id or transitions.get(delivery.status) != target:
            raise PermissionDenied('This status change is not permitted.')
        delivery.status = target
        delivery.save(update_fields=['status', 'updated_at'])
        return Response(DeliverySerializer(delivery).data)


class DocumentUpload(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        delivery = get_object_or_404(visible_deliveries(request.user), pk=pk)
        if request.user.id not in (delivery.farmer.user_id, delivery.driver_id):
            raise PermissionDenied('Only the farmer or assigned driver may upload documents.')
        file = request.FILES.get('file')
        kind = request.data.get('kind')
        if kind not in DeliveryDocument.Kind.values or not file:
            raise ValidationError('Choose a POD or PRCN image to upload.')
        if file.size > 10 * 1024 * 1024:
            raise ValidationError('The image must be 10 MB or smaller.')
        from PIL import Image, UnidentifiedImageError
        try:
            image = Image.open(file)
            if image.format not in ('JPEG', 'PNG'):
                raise ValueError('Unsupported image format')
            image.verify()
            file.seek(0)
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            raise ValidationError('Upload a valid JPEG or PNG image.')
        reference = str(request.data.get('reference', '')).strip()
        if len(reference) > 100:
            raise ValidationError('Reference must be 100 characters or fewer.')
        document = DeliveryDocument.objects.create(delivery=delivery, kind=kind, reference=reference, file=file, uploaded_by=request.user)
        return Response(DocumentSerializer(document).data, status=status.HTTP_201_CREATED)


class DocumentDownload(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk, document_id):
        delivery = get_object_or_404(visible_deliveries(request.user), pk=pk)
        doc = get_object_or_404(DeliveryDocument, pk=document_id, delivery=delivery)
        return FileResponse(doc.file.open('rb'), as_attachment=True, filename=f'{doc.kind}-{doc.id}.image', content_type='application/octet-stream')


class DriverLocation(APIView):
    """One short-lived fix per moving delivery, scoped to its current driver."""
    permission_classes = [IsAuthenticated]

    def _delivery(self, request, pk):
        delivery = get_object_or_404(
            visible_deliveries(request.user).select_related('farmer'), pk=pk,
        )
        return delivery, f'delivery-fix:{delivery.pk}:{delivery.driver_id}'

    def get(self, request, pk):
        delivery, key = self._delivery(request, pk)
        if request.user.pk not in (delivery.farmer.user_id, delivery.driver_id):
            raise PermissionDenied()
        moving = delivery.status in Delivery.MOVING_STATUSES and delivery.driver_id is not None
        return Response({
            'status': delivery.status,
            'fix': cache.get(key) if moving else None,
        }, headers={'Cache-Control': 'private, no-store'})

    def post(self, request, pk):
        delivery, key = self._delivery(request, pk)
        if request.user.role != 'driver' or delivery.driver_id != request.user.pk:
            raise PermissionDenied()
        if request.data.get('stop') is True:
            cache.delete(key)
            return Response(status=204)
        if delivery.status not in Delivery.MOVING_STATUSES:
            raise PermissionDenied('Location sharing requires a moving delivery.')
        serializer = DriverFixSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        age = (timezone.now() - serializer.validated_data['captured_at']).total_seconds()
        cache.set(key, dict(serializer.data), timeout=max(1, min(90, int(90 - age))))
        return Response(status=204)
