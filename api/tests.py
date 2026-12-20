from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.test.utils import override_settings
from rest_framework.test import APIClient

from .models import ContactInquiry, Project


class PortfolioApiTests(TestCase):
    def setUp(self):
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
        ), patch('api.views.resend.Emails.send') as send_email:
            response = self.client.post('/api/contact/', {
                'name': 'Shashwat',
                'email': 'shashwat@example.com',
                'booking_slot': 'Monday 10:00 AM',
                'message': 'Test message',
                'status': 'confirmed',
            })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(ContactInquiry.objects.count(), 1)
        inquiry = ContactInquiry.objects.get()
        self.assertEqual(inquiry.status, 'pending')
        send_email.assert_called_once()
        email_params = send_email.call_args.args[0]
        self.assertEqual(email_params['to'], ['owner@example.com'])
        self.assertEqual(email_params['reply_to'], inquiry.email)
        self.assertIn('Booking slot (IST): Monday 10:00 AM', email_params['text'])

        response = self.client.get('/api/contact/')
        self.assertEqual(response.status_code, 401)

    @override_settings(
        RESEND_API_KEY='test-resend-key',
        RESEND_FROM_EMAIL='onboarding@resend.dev',
        OWNER_EMAIL='owner@example.com',
    )
    @patch('api.views.resend.Emails.send')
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
