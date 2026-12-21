from django.contrib import admin
from django.contrib import messages
from .models import Project, Note, ContactInquiry, EmailNotification, EmailTemplate
from .services.notifications import send_client_status_update

admin.site.register(Project)
admin.site.register(Note)


@admin.register(EmailTemplate)
class EmailTemplateAdmin(admin.ModelAdmin):
    list_display = ('key',)
    readonly_fields = ('key',)

    def has_add_permission(self, request):
        return False


@admin.register(ContactInquiry)
class ContactInquiryAdmin(admin.ModelAdmin):
    list_display = ('name', 'email', 'status', 'created_at', 'confirmed_at')
    list_filter = ('status',)
    readonly_fields = ('created_at', 'confirmed_at')

    def save_model(self, request, obj, form, change):
        previous_status = None
        if change:
            previous_status = ContactInquiry.objects.only('status').get(pk=obj.pk).status
        super().save_model(request, obj, form, change)
        if obj.status not in ('confirmed', 'quoted'):
            return

        idempotency_key = f'inquiry:{obj.pk}:status:{obj.status}'
        failed_notification_exists = EmailNotification.objects.filter(
            idempotency_key=idempotency_key,
            state=EmailNotification.State.FAILED,
        ).exists()
        if obj.status == previous_status and not failed_notification_exists:
            return

        sent = send_client_status_update(obj, request)
        if sent:
            self.message_user(
                request,
                f'Status update email sent to {obj.email}.',
                level=messages.SUCCESS,
            )
        elif EmailNotification.objects.filter(
            idempotency_key=idempotency_key,
            state=EmailNotification.State.FAILED,
        ).exists():
            self.message_user(
                request,
                'Inquiry saved, but its email failed. Verify RESEND_FROM_EMAIL '
                'uses a Resend-verified domain and check server logs.',
                level=messages.ERROR,
            )