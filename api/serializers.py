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

    def to_internal_value(self, data):
        normalized_data = data.copy()

        if (
            not normalized_data.get('project_type')
            and normalized_data.get('projectType')
        ):
            normalized_data['project_type'] = normalized_data['projectType']

        if not normalized_data.get('booking_slot'):
            booking_slot = normalized_data.get('bookingSlot')
            preferred_date = (
                normalized_data.get('preferredDate')
                or normalized_data.get('preferred_date')
            )
            preferred_slot = (
                normalized_data.get('preferredSlot')
                or normalized_data.get('preferred_slot')
            )
            if preferred_date or preferred_slot:
                booking_slot = ' · '.join(
                    value.strip()
                    for value in (preferred_date, preferred_slot)
                    if isinstance(value, str) and value.strip()
                )
            if booking_slot:
                normalized_data['booking_slot'] = booking_slot

        return super().to_internal_value(normalized_data)