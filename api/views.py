from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, throttle_classes  # type: ignore[import-not-found]
from rest_framework.response import Response  # type: ignore[import-not-found]
from rest_framework import status  # type: ignore[import-not-found]
from rest_framework.permissions import AllowAny
from rest_framework.throttling import AnonRateThrottle
from rest_framework.permissions import IsAdminUser
from rest_framework import serializers
from .models import Project, Note, ContactInquiry
from .serializers import ProjectSerializer, NoteSerializer, ContactInquirySerializer
from .services.notifications import (
    send_client_inquiry_receipt,
    send_client_status_update,
    send_owner_inquiry_alert,
)


class ContactRateThrottle(AnonRateThrottle):
    scope = 'contact'


@api_view(['GET'])
@permission_classes([AllowAny])
def health_check(request):
    return Response({'status': 'ok', 'service': 'shashwat-django-portfolio-api'})

@api_view(['GET', 'POST'])
@permission_classes([AllowAny])
def project_list(request):
    if request.method == 'GET':
        projects = Project.objects.all().order_by('order', '-id')
        return Response(ProjectSerializer(projects, many=True).data)
    if not request.user.is_authenticated or not request.user.is_staff:
        return Response(
            {'detail': 'Authentication credentials were not provided.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )
    serializer = ProjectSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@api_view(['GET', 'POST'])
@permission_classes([AllowAny])
def note_list(request):
    if request.method == 'GET':
        notes = Note.objects.all().order_by('-published_at')
        return Response(NoteSerializer(notes, many=True).data)
    if not request.user.is_authenticated or not request.user.is_staff:
        return Response(
            {'detail': 'Authentication credentials were not provided.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )
    serializer = NoteSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@api_view(['GET', 'POST'])
@permission_classes([AllowAny])
@throttle_classes([ContactRateThrottle])
def contact_submit(request):
    if request.method == 'GET':
        if not request.user.is_authenticated or not request.user.is_staff:
            return Response(
                {'detail': 'Authentication credentials were not provided.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        inquiries = ContactInquiry.objects.all().order_by('-created_at')
        return Response(ContactInquirySerializer(inquiries, many=True).data)
    serializer = ContactInquirySerializer(data=request.data)
    if serializer.is_valid():
        inquiry = serializer.save()
        send_owner_inquiry_alert(inquiry, request)
        send_client_inquiry_receipt(inquiry, request)
        return Response({'status': 'saved', 'data': serializer.data}, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class ClientConfirmationSerializer(serializers.Serializer):
    budget = serializers.CharField(required=False, allow_blank=True, max_length=80)
    meeting_link = serializers.URLField(required=False, allow_blank=True)


@api_view(['POST'])
@permission_classes([IsAdminUser])
def send_client_confirmation(request, pk):
    try:
        inquiry = ContactInquiry.objects.get(pk=pk)
    except ContactInquiry.DoesNotExist:
        return Response({'detail': 'Inquiry not found.'}, status=status.HTTP_404_NOT_FOUND)

    serializer = ClientConfirmationSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    budget = serializer.validated_data.get('budget', inquiry.quoted_budget)
    meeting_link = serializer.validated_data.get('meeting_link', inquiry.meeting_link)
    status_changed = inquiry.status != 'confirmed'
    inquiry.status = 'confirmed'
    inquiry.quoted_budget = budget
    inquiry.meeting_link = meeting_link
    inquiry.confirmed_at = timezone.now()
    inquiry.save(update_fields=('status', 'quoted_budget', 'meeting_link', 'confirmed_at'))
    sent = send_client_status_update(inquiry, request) if status_changed else False
    return Response({'sent': sent, 'id': inquiry.id, 'to': inquiry.email})