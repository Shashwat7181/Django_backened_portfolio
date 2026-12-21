import base64
import logging
from urllib.parse import urlsplit

import resend
from django.conf import settings
from django.db import transaction
from django.template import Context, engines
from django.template.loader import render_to_string
from django.urls import reverse

from api.models import EmailNotification, EmailTemplate

logger = logging.getLogger(__name__)


EMAIL_BANNER_CONTENT_ID = 'shashwat-email-banner'


def _safe_http_url(value):
    value = (value or '').strip()
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ''
    if parsed.scheme in ('http', 'https') and parsed.netloc:
        return value
    return ''


def _optional(value):
    return value.strip() if value and value.strip() else 'Not provided'


def _banner_attachment():
    banner_path = (
        settings.BASE_DIR
        / 'api'
        / 'static'
        / 'api'
        / 'images'
        / 'email-brand-banner.gif'
    )
    return {
        'filename': banner_path.name,
        'content': base64.b64encode(banner_path.read_bytes()).decode('ascii'),
        'content_id': EMAIL_BANNER_CONTENT_ID,
    }


def _build_context(inquiry, request=None):
    site_url = _safe_http_url(settings.PORTFOLIO_SITE_URL)
    view_url = _safe_http_url(settings.EMAIL_VIEW_IN_BROWSER_URL) or site_url
    admin_url = ''
    if site_url:
        admin_path = reverse('admin:api_contactinquiry_change', args=(inquiry.pk,))
        admin_url = f'{site_url.rstrip("/")}{admin_path}'
    elif request is not None:
        admin_url = request.build_absolute_uri(
            reverse('admin:api_contactinquiry_change', args=(inquiry.pk,))
        )
    return {
        'inquiry': inquiry,
        'client': _optional(inquiry.name),
        'email': _optional(inquiry.email),
        'project_type': _optional(inquiry.project_type),
        'timeline': _optional(inquiry.timeline),
        'budget': _optional(inquiry.budget),
        'quoted_budget': _optional(inquiry.quoted_budget),
        'booking_slot': _optional(inquiry.booking_slot),
        'status_label': inquiry.get_status_display(),
        'project_details': inquiry.message.strip() or 'No project details provided.',
        'meeting_link': _safe_http_url(inquiry.meeting_link),
        'admin_url': admin_url,
        'view_url': view_url,
        'banner_url': f'cid:{EMAIL_BANNER_CONTENT_ID}',
    }


def _reserve_notification(inquiry, idempotency_key):
    with transaction.atomic():
        notification, created = EmailNotification.objects.get_or_create(
            idempotency_key=idempotency_key,
            defaults={'inquiry': inquiry, 'state': EmailNotification.State.PENDING},
        )
        if created:
            return notification

        notification = EmailNotification.objects.select_for_update().get(
            pk=notification.pk
        )
        if notification.state != EmailNotification.State.FAILED:
            return None

        notification.state = EmailNotification.State.PENDING
        notification.last_error = ''
        notification.save(update_fields=('state', 'last_error', 'updated_at'))
        return notification


def _render_email_templates(template_name, context):
    stored_template = EmailTemplate.objects.filter(key=template_name).first()
    engine = engines['django']

    def render_variant(field_name, extension):
        source = getattr(stored_template, field_name, '') if stored_template else ''
        if source:
            template = engine.engine.from_string(source)
            return template.render(
                Context(context, autoescape=field_name == 'html_content')
            )
        return render_to_string(f'emails/{template_name}.{extension}', context)

    html_content = render_variant('html_content', 'html')
    text_content = render_variant('text_content', 'txt')
    return html_content, text_content


def _send_notification(inquiry, request, *, kind, idempotency_key, template, subject, to, reply_to=None):
    notification = _reserve_notification(inquiry, idempotency_key)
    if notification is None:
        logger.info('Skipping duplicate email notification %s', idempotency_key)
        return False

    missing_setting = next(
        (
            setting_name
            for setting_name, value in (
                ('RESEND_API_KEY', settings.RESEND_API_KEY),
                ('RESEND_FROM_EMAIL', settings.RESEND_FROM_EMAIL),
            )
            if not value
        ),
        None,
    )
    if missing_setting:
        error = f'{missing_setting} is not configured'
        logger.warning('Skipping email notification %s: %s', idempotency_key, error)
        notification.state = EmailNotification.State.FAILED
        notification.last_error = error
        notification.save(update_fields=('state', 'last_error', 'updated_at'))
        return False
    if not to:
        error = 'Email recipient is not configured'
        logger.warning('Skipping email notification %s: %s', idempotency_key, error)
        notification.state = EmailNotification.State.FAILED
        notification.last_error = error
        notification.save(update_fields=('state', 'last_error', 'updated_at'))
        return False

    try:
        context = _build_context(inquiry, request)
        html_content, text_content = _render_email_templates(template, context)
        resend.api_key = settings.RESEND_API_KEY
        payload = {
            'from': settings.RESEND_FROM_EMAIL,
            'to': [to],
            'subject': subject,
            'html': html_content,
            'text': text_content,
            'attachments': [_banner_attachment()],
        }
        if reply_to:
            payload['reply_to'] = reply_to
        resend.Emails.send(payload)
    except Exception as exc:
        logger.exception('Unable to send %s notification for inquiry %s', kind, inquiry.pk)
        notification.state = EmailNotification.State.FAILED
        notification.last_error = str(exc)[:2000]
        notification.save(update_fields=('state', 'last_error', 'updated_at'))
        return False

    notification.state = EmailNotification.State.SENT
    notification.last_error = ''
    notification.save(update_fields=('state', 'last_error', 'updated_at'))
    return True


def send_owner_inquiry_alert(inquiry, request=None):
    return _send_notification(
        inquiry,
        request,
        kind='owner inquiry alert',
        idempotency_key=f'inquiry:{inquiry.pk}:owner-alert',
        template='owner_inquiry_alert',
        subject=f'New project enquiry from {inquiry.name}',
        to=settings.OWNER_EMAIL,
        reply_to=inquiry.email,
    )


def send_client_inquiry_receipt(inquiry, request=None):
    return _send_notification(
        inquiry,
        request,
        kind='client inquiry receipt',
        idempotency_key=f'inquiry:{inquiry.pk}:client-receipt',
        template='client_inquiry_receipt',
        subject='We received your project enquiry',
        to=inquiry.email,
        reply_to=settings.OWNER_EMAIL or None,
    )


def send_client_status_update(inquiry, request=None):
    if inquiry.status not in ('confirmed', 'quoted'):
        return False
    return _send_notification(
        inquiry,
        request,
        kind='client status update',
        idempotency_key=f'inquiry:{inquiry.pk}:status:{inquiry.status}',
        template='client_status_update',
        subject=f'Your project enquiry is {inquiry.get_status_display().lower()}',
        to=inquiry.email,
        reply_to=settings.OWNER_EMAIL or None,
    )
