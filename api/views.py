from html import escape

import resend
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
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


class ContactRateThrottle(AnonRateThrottle):
    scope = 'contact'


def _send_owner_alert(inquiry):
    if not settings.RESEND_API_KEY:
        raise ImproperlyConfigured('RESEND_API_KEY must be configured to send inquiry alerts')
    if not settings.OWNER_EMAIL:
        raise ImproperlyConfigured('OWNER_EMAIL must be configured to send inquiry alerts')

    resend.api_key = settings.RESEND_API_KEY
    booking_slot = inquiry.booking_slot or 'Not selected'
    details = inquiry.message
    resend.Emails.send({
        'from': settings.RESEND_FROM_EMAIL,
        'to': [settings.OWNER_EMAIL],
        'reply_to': inquiry.email,
        'subject': f'New project enquiry from {inquiry.name}',
        'text': (
            f'Client: {inquiry.name}\n'
            f'Email: {inquiry.email}\n'
            f'Booking slot (IST): {booking_slot}\n\n'
            f'Project details:\n{details}'
        ),
        'html': (
            f'<p><strong>Client:</strong> {escape(inquiry.name)}</p>'
            f'<p><strong>Email:</strong> {escape(inquiry.email)}</p>'
            f'<p><strong>Booking slot (IST):</strong> {escape(booking_slot)}</p>'
            f'<p><strong>Project details:</strong><br>{escape(details).replace(chr(10), "<br>")}</p>'
        ),
    })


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
        _send_owner_alert(inquiry)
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

    if not settings.RESEND_API_KEY:
        raise ImproperlyConfigured('RESEND_API_KEY must be configured to send confirmations')

    budget = serializer.validated_data.get('budget', inquiry.quoted_budget)
    meeting_link = serializer.validated_data.get('meeting_link', inquiry.meeting_link)
    reply_to = settings.OWNER_EMAIL or settings.RESEND_FROM_EMAIL
    resend.api_key = settings.RESEND_API_KEY
    resend.Emails.send({
        'from': settings.RESEND_FROM_EMAIL,
        'to': [inquiry.email],
        'reply_to': reply_to,
        'subject': 'Your project enquiry confirmation',
        'text': (
            f'Hi {inquiry.name},\n\n'
            'Thank you for reaching out. Your project enquiry is confirmed.\n'
            f'Quoted budget: {budget or "To be discussed"}\n'
            f'Meeting link: {meeting_link or "To be shared"}\n\n'
            'We look forward to speaking with you.'
        ),
        'html': (
            f'<p>Hi {escape(inquiry.name)},</p>'
            '<p>Thank you for reaching out. Your project enquiry is confirmed.</p>'
            f'<p><strong>Quoted budget:</strong> {escape(budget or "To be discussed")}</p>'
            f'<p><strong>Meeting link:</strong> {escape(meeting_link or "To be shared")}</p>'
            '<p>We look forward to speaking with you.</p>'
        ),
    })

    inquiry.status = 'confirmed'
    inquiry.quoted_budget = budget
    inquiry.meeting_link = meeting_link
    inquiry.confirmed_at = timezone.now()
    inquiry.save(update_fields=('status', 'quoted_budget', 'meeting_link', 'confirmed_at'))
    return Response({'sent': True, 'id': inquiry.id, 'to': inquiry.email})