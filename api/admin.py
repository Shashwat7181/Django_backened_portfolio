from django.contrib import admin
from .models import Project, Note, ContactInquiry

admin.site.register(Project)
admin.site.register(Note)

@admin.register(ContactInquiry)
class ContactInquiryAdmin(admin.ModelAdmin):
    list_display = ('name', 'email', 'status', 'created_at', 'confirmed_at')
    list_filter = ('status',)
    readonly_fields = ('created_at', 'confirmed_at')