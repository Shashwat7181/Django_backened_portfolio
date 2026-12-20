from django.contrib import admin
from .models import Project, Note, ContactInquiry
from .services.notifications import send_client_status_update

admin.site.register(Project)
admin.site.register(Note)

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
        if obj.status in ('confirmed', 'quoted') and obj.status != previous_status:
            send_client_status_update(obj, request)