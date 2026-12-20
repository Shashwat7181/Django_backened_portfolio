from rest_framework import serializers  # type: ignore[import-not-found]
from .models import Project, Note, ContactInquiry

class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = '__all__'
        read_only_fields = ('created_at',)

class NoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Note
        fields = '__all__'
        read_only_fields = ('published_at',)

class ContactInquirySerializer(serializers.ModelSerializer):
    class Meta:
        model = ContactInquiry
        fields = '__all__'
        read_only_fields = (
            'status',
            'quoted_budget',
            'meeting_link',
            'confirmed_at',
            'created_at',
        )