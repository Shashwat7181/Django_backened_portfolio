import base64
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.test.utils import override_settings
from rest_framework.test import APIClient

from .models import ContactInquiry, EmailNotification, EmailTemplate, Project


class PortfolioApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_health_check(self):
        response = self.client.get('/api/health/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'ok')

    def test_public_project_list(self):
        Project.objects.create(title='Project', slug='project', summary='Summary')
        response = self.client.get('/api/projects/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)

    def test_project_create_requires_staff_user(self):
        response = self.client.post('/api/projects/', {
            'title': 'Project',
            'slug': 'project',
            'summary': 'Summary',
            'tech_stack': 'Django',
        })
        self.assertEqual(response.status_code, 401)

        staff = User.objects.create_user('staff', password='test-password', is_staff=True)
        self.client.force_authenticate(staff)
        response = self.client.post('/api/projects/', {
            'title': 'Project',
            'slug': 'project',
            'summary': 'Summary',
            'tech_stack': 'Django',
        })
        self.assertEqual(response.status_code, 201)

    def test_contact_submission_is_public_but_list_is_private(self):
        with override_settings(
            RESEND_API_KEY='test-resend-key',
            RESEND_FROM_EMAIL='onboarding@resend.dev',
            OWNER_EMAIL='owner@example.com',
        ), patch('api.services.notifications.resend.Emails.send') as send_email:
            response = self.client.post('/api/contact/', {
                'name': 'Shashwat',
                'email': 'shashwat@example.com',
                'project_type': 'Portfolio website',
                'timeline': 'Within two months',
                'budget': '$2,000-$3,000',
                'booking_slot': 'Monday 10:00 AM',
                'message': '<script>alert("x")</script>\nTest message',
                'status': 'confirmed',
            })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(ContactInquiry.objects.count(), 1)
        inquiry = ContactInquiry.objects.get()
        self.assertEqual(inquiry.status, 'pending')
        self.assertEqual(inquiry.project_type, 'Portfolio website')
        self.assertEqual(inquiry.timeline, 'Within two months')
        self.assertEqual(inquiry.budget, '$2,000-$3,000')
        self.assertEqual(send_email.call_count, 2)
        email_params = send_email.call_args_list[0].args[0]
        self.assertEqual(email_params['to'], ['owner@example.com'])
        self.assertEqual(email_params['reply_to'], inquiry.email)
        self.assertIn('BOOKED CONSULTATION SLOT · IST: Monday 10:00 AM', email_params['text'])
        self.assertIn('Project type: Portfolio website', email_params['text'])
        self.assertIn('Timeline: Within two months', email_params['text'])
        self.assertIn('Budget: $2,000-$3,000', email_params['text'])
        self.assertIn('SHASHWAT MISHRA', email_params['html'])
        self.assertIn('Booked consultation', email_params['html'])
        self.assertIn('Monday 10:00 AM', email_params['html'])
        self.assertIn('Pending', email_params['html'])
        self.assertIn(
            f'https://shashwatmishra.ai.studio/admin/api/contactinquiry/{inquiry.pk}/change/',
            email_params['html'],
        )
        self.assertIn('&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;', email_params['html'])
        self.assertNotIn('<script>', email_params['html'])
        receipt_params = send_email.call_args_list[1].args[0]
        self.assertEqual(receipt_params['to'], [inquiry.email])
        self.assertIn('Your project enquiry is safely with me', receipt_params['text'])
        self.assertIn('YOUR BOOKED SLOT · INDIA STANDARD TIME: Monday 10:00 AM', receipt_params['text'])
        self.assertIn('Monday 10:00 AM', receipt_params['html'])
        self.assertIn('Thanks for reaching out, Shashwat.', receipt_params['html'])
        for params in (email_params, receipt_params):
            self.assertIn('SHASHWAT MISHRA', params['html'])
            self.assertIn('#f15b3a', params['html'])
            self.assertIn('src="cid:shashwat-email-banner"', params['html'])
            attachment = params['attachments'][0]
            self.assertEqual(attachment['content_id'], 'shashwat-email-banner')
            self.assertTrue(
                base64.b64decode(attachment['content']).startswith(b'GIF89a')
            )

        response = self.client.get('/api/contact/')
        self.assertEqual(response.status_code, 401)

    def test_contact_submission_succeeds_without_resend_api_key(self):
        with override_settings(
            RESEND_API_KEY='',
            RESEND_FROM_EMAIL='onboarding@resend.dev',
            OWNER_EMAIL='owner@example.com',
        ), patch('api.services.notifications.resend.Emails.send') as send_email:
            response = self.client.post('/api/contact/', {
                'name': 'Client',
                'email': 'client@example.com',
                'message': 'Project details',
            }, format='json')

        self.assertEqual(response.status_code, 201)
        self.assertEqual(ContactInquiry.objects.count(), 1)
        send_email.assert_not_called()
        inquiry = ContactInquiry.objects.get()
        self.assertEqual(inquiry.project_type, '')
        self.assertEqual(inquiry.timeline, '')
        self.assertEqual(inquiry.budget, '')

    @override_settings(
        RESEND_API_KEY='test-resend-key',
        RESEND_FROM_EMAIL='onboarding@resend.dev',
        OWNER_EMAIL='owner@example.com',
    )
    @patch('api.services.notifications.resend.Emails.send')
    def test_database_email_template_overrides_bundled_template(self, send_email):
        EmailTemplate.objects.update_or_create(
            key=EmailTemplate.Key.CLIENT_INQUIRY_RECEIPT,
            defaults={
                'html_content': (
                    '<html><head><style>p { color: red; }</style>'
                    '<script>window.alert("Hi");</script></head><body>'
                    '<p>Welcome, {{ client }}.</p>'
                    '</body></html>'
                ),
                'text_content': 'Welcome, {{ client }}.',
            },
        )

        response = self.client.post('/api/contact/', {
            'name': '<Client>',
            'email': 'client@example.com',
            'message': 'Project details',
        }, format='json')

        self.assertEqual(response.status_code, 201)
        client_email = send_email.call_args_list[1].args[0]
        self.assertEqual(
            client_email['html'],
            '<html><head><style>p { color: red; }</style>'
            '<script>window.alert("Hi");</script></head><body>'
            '<p>Welcome, &lt;Client&gt;.</p>'
            '</body></html>',
        )
        self.assertEqual(client_email['text'], 'Welcome, <Client>.')

    def test_email_template_admin_shows_html_code_editor(self):
        email_template = EmailTemplate.objects.get(
            key=EmailTemplate.Key.CLIENT_INQUIRY_RECEIPT,
        )
        admin_user = User.objects.create_superuser(
            'admin',
            email='admin@example.com',
            password='test-password',
        )
        self.client.force_login(admin_user)

        response = self.client.get(
            f'/admin/api/emailtemplate/{email_template.pk}/change/',
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="html_content"')
        self.assertContains(
            response,
            'Paste your complete HTML with embedded style and script blocks.',
        )
        self.assertEqual(
            self.client.get('/admin/api/emailtemplate/add/').status_code,
            403,
        )

    @override_settings(
        RESEND_API_KEY='test-resend-key',
        RESEND_FROM_EMAIL='onboarding@resend.dev',
        OWNER_EMAIL='owner@example.com',
    )
    @patch('api.services.notifications.resend.Emails.send')
    def test_booked_frontend_slot_is_saved_and_included_in_emails(self, send_email):
        response = self.client.post('/api/contact/', {
            'name': 'Booked client',
            'email': 'booked@example.com',
            'projectType': 'Portfolio website',
            'timeline': 'Within two weeks',
            'preferredDate': '2026-12-24',
            'preferredSlot': '10:30 AM',
            'message': 'Discuss a new website',
        }, format='json')

        self.assertEqual(response.status_code, 201)
        inquiry = ContactInquiry.objects.get()
        self.assertEqual(inquiry.project_type, 'Portfolio website')
        self.assertEqual(inquiry.booking_slot, '2026-12-24 · 10:30 AM')

        owner_email, client_email = [
            call.args[0] for call in send_email.call_args_list
        ]
        expected_slot = '2026-12-24 · 10:30 AM'
        self.assertIn(expected_slot, owner_email['text'])
        self.assertIn(expected_slot, client_email['text'])
        self.assertIn(expected_slot, owner_email['html'])
        self.assertIn(expected_slot, client_email['html'])

    def test_versioned_contact_endpoint_supports_post_and_options(self):
        preflight = self.client.options(
            '/api/v1/contact/',
            HTTP_ORIGIN='https://shashwatmishra.ai.studio',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='content-type',
        )
        self.assertEqual(preflight.status_code, 200)
        self.assertEqual(
            preflight['Access-Control-Allow-Origin'],
            'https://shashwatmishra.ai.studio',
        )
        self.assertIn('POST', preflight['Access-Control-Allow-Methods'])

        with override_settings(
            RESEND_API_KEY='test-resend-key',
            RESEND_FROM_EMAIL='onboarding@resend.dev',
            OWNER_EMAIL='owner@example.com',
        ), patch('api.services.notifications.resend.Emails.send') as send_email:
            response = self.client.post('/api/v1/contact/', {
                'name': 'Versioned client',
                'email': 'versioned@example.com',
                'message': 'Project enquiry',
            }, format='json')

        self.assertEqual(response.status_code, 201)
        inquiry = ContactInquiry.objects.get()
        self.assertEqual(inquiry.email, 'versioned@example.com')
        self.assertEqual(send_email.call_count, 2)
        email_params = send_email.call_args_list[0].args[0]
        self.assertIn('Project type: Not provided', email_params['text'])
        self.assertIn('Timeline: Not provided', email_params['text'])
        self.assertIn('Budget: Not provided', email_params['text'])
        self.assertIn('BOOKED CONSULTATION SLOT · IST: Not provided', email_params['text'])
        self.assertNotIn('<script>', send_email.call_args_list[1].args[0]['html'])

    @override_settings(
        RESEND_API_KEY='test-resend-key',
        RESEND_FROM_EMAIL='onboarding@resend.dev',
        OWNER_EMAIL='owner@example.com',
    )
    @patch('api.services.notifications.resend.Emails.send')
    def test_staff_can_send_client_confirmation(self, send_email):
        inquiry = ContactInquiry.objects.create(
            name='Client',
            email='client@example.com',
            booking_slot='Tuesday 11:00 AM IST',
            message='Need a portfolio website',
        )
        staff = User.objects.create_user('staff', password='test-password', is_staff=True)
        self.client.force_authenticate(staff)

        response = self.client.post(
            f'/api/contact/{inquiry.pk}/send-confirmation/',
            {'budget': '$1,000', 'meeting_link': 'https://meet.example.com/abc'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            'sent': True,
            'id': inquiry.id,
            'to': inquiry.email,
        })
        send_email.assert_called_once()
        email_params = send_email.call_args.args[0]
        self.assertEqual(email_params['to'], [inquiry.email])
        self.assertEqual(email_params['reply_to'], 'owner@example.com')

        inquiry.refresh_from_db()
        self.assertEqual(inquiry.status, 'confirmed')
        self.assertEqual(inquiry.quoted_budget, '$1,000')
        self.assertEqual(inquiry.meeting_link, 'https://meet.example.com/abc')
        self.assertIsNotNone(inquiry.confirmed_at)

    @override_settings(
        RESEND_API_KEY='test-resend-key',
        RESEND_FROM_EMAIL='onboarding@resend.dev',
        OWNER_EMAIL='owner@example.com',
    )
    @patch('api.services.notifications.resend.Emails.send')
    def test_admin_status_change_sends_idempotent_status_email(self, send_email):
        from django.contrib.admin.sites import AdminSite
        from django.test import RequestFactory
        from types import SimpleNamespace

        from .admin import ContactInquiryAdmin

        inquiry = ContactInquiry.objects.create(
            name='Client',
            email='client@example.com',
            booking_slot='Friday 4:30 PM IST',
            message='Project details',
        )
        request = RequestFactory().post(f'/admin/api/contactinquiry/{inquiry.pk}/change/')
        admin_instance = ContactInquiryAdmin(ContactInquiry, AdminSite())

        with patch.object(admin_instance, 'message_user') as message_user:
            inquiry.status = 'quoted'
            inquiry.quoted_budget = '$1,500'
            admin_instance.save_model(request, inquiry, SimpleNamespace(), change=True)

            self.assertEqual(send_email.call_count, 1)
            params = send_email.call_args.args[0]
            self.assertEqual(params['to'], [inquiry.email])
            self.assertIn('Your project enquiry is now quoted.', params['text'])
            self.assertIn('Quoted budget: $1,500', params['text'])
            self.assertIn('Your booked slot · India Standard Time: Friday 4:30 PM IST', params['text'])
            self.assertIn('Friday 4:30 PM IST', params['html'])
            self.assertIn('SHASHWAT MISHRA', params['html'])
            self.assertIn('#f15b3a', params['html'])
            self.assertIn('src="cid:shashwat-email-banner"', params['html'])
            self.assertEqual(
                params['attachments'][0]['content_id'],
                'shashwat-email-banner',
            )

            from .services.notifications import send_client_status_update

            self.assertFalse(send_client_status_update(inquiry, request))
            inquiry.status = 'confirmed'
            admin_instance.save_model(request, inquiry, SimpleNamespace(), change=True)
            self.assertEqual(send_email.call_count, 2)
            self.assertIn(
                'Your project enquiry is now confirmed.',
                send_email.call_args_list[1].args[0]['text'],
            )
            self.assertEqual(message_user.call_count, 2)

    @override_settings(
        RESEND_API_KEY='test-resend-key',
        RESEND_FROM_EMAIL='notifications@example.com',
        OWNER_EMAIL='owner@example.com',
    )
    @patch(
        'api.services.notifications.resend.Emails.send',
        side_effect=[RuntimeError('Resend rejected sender'), None],
    )
    def test_admin_can_retry_failed_status_email_without_changing_status(self, send_email):
        from django.contrib.admin.sites import AdminSite
        from django.test import RequestFactory
        from types import SimpleNamespace

        from .admin import ContactInquiryAdmin

        inquiry = ContactInquiry.objects.create(
            name='Client',
            email='client@example.com',
            message='Project details',
        )
        request = RequestFactory().post(f'/admin/api/contactinquiry/{inquiry.pk}/change/')
        admin_instance = ContactInquiryAdmin(ContactInquiry, AdminSite())
        inquiry.status = 'confirmed'

        with patch.object(admin_instance, 'message_user') as message_user:
            admin_instance.save_model(request, inquiry, SimpleNamespace(), change=True)
            failed_notification = EmailNotification.objects.get(
                idempotency_key=f'inquiry:{inquiry.pk}:status:confirmed',
            )
            self.assertEqual(failed_notification.state, EmailNotification.State.FAILED)

            admin_instance.save_model(request, inquiry, SimpleNamespace(), change=True)

        self.assertEqual(send_email.call_count, 2)
        failed_notification.refresh_from_db()
        self.assertEqual(failed_notification.state, EmailNotification.State.SENT)
        self.assertEqual(message_user.call_count, 2)

    @override_settings(
        RESEND_API_KEY='test-resend-key',
        RESEND_FROM_EMAIL='',
        OWNER_EMAIL='owner@example.com',
    )
    @patch('api.services.notifications.resend.Emails.send')
    def test_notification_skips_and_records_missing_verified_sender(self, send_email):
        response = self.client.post('/api/contact/', {
            'name': 'Client',
            'email': 'client@example.com',
            'message': 'Project details',
        }, format='json')

        self.assertEqual(response.status_code, 201)
        send_email.assert_not_called()
        failures = EmailNotification.objects.values_list('last_error', flat=True)
        self.assertEqual(set(failures), {'RESEND_FROM_EMAIL is not configured'})

    @override_settings(
        RESEND_API_KEY='test-resend-key',
        RESEND_FROM_EMAIL='onboarding@resend.dev',
        OWNER_EMAIL='owner@example.com',
    )
    @patch('api.services.notifications.resend.Emails.send', side_effect=RuntimeError('Resend unavailable'))
    def test_contact_persists_when_notification_delivery_fails(self, send_email):
        response = self.client.post('/api/contact/', {
            'name': 'Client',
            'email': 'client@example.com',
            'message': 'Project details',
        }, format='json')

        self.assertEqual(response.status_code, 201)
        self.assertEqual(ContactInquiry.objects.count(), 1)
        self.assertEqual(send_email.call_count, 2)
        self.assertEqual(
            set(ContactInquiry.objects.get().email_notifications.values_list('state', flat=True)),
            {'failed'},
        )

    def test_confirmation_requires_admin(self):
        inquiry = ContactInquiry.objects.create(
            name='Client',
            email='client@example.com',
            message='Project details',
        )
        response = self.client.post(
            f'/api/contact/{inquiry.pk}/send-confirmation/',
            {},
            format='json',
        )
        self.assertEqual(response.status_code, 403)
