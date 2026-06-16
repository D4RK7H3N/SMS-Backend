"""
Serializers for School Configuration API.
"""
from rest_framework import serializers
from .models import SchoolConfiguration


class SchoolConfigurationSerializer(serializers.ModelSerializer):
    full_address = serializers.CharField(source='get_full_address', read_only=True)
    contact_info = serializers.CharField(source='get_contact_info', read_only=True)
    logo_url = serializers.SerializerMethodField()
    header_logo_url = serializers.SerializerMethodField()

    class Meta:
        model = SchoolConfiguration
        fields = [
            'id',
            'school_name',
            'school_short_name',
            'tagline',
            'address_line1',
            'address_line2',
            'city',
            'province',
            'zip_code',
            'country',
            'full_address',
            'phone_number',
            'mobile_number',
            'email',
            'website',
            'logo',
            'logo_url',
            'header_logo',
            'header_logo_url',
            'receipt_header_text',
            'receipt_footer_text',
            'student_id_prefix',
            'current_academic_year',
            'facebook_url',
            'twitter_url',
            'instagram_url',
            'contact_info',
            'updated_at'
        ]
        read_only_fields = ['id', 'updated_at', 'full_address', 'contact_info']

    def get_logo_url(self, obj):
        if obj.logo:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.logo.url)
            return obj.logo.url
        return None

    def get_header_logo_url(self, obj):
        if obj.header_logo:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.header_logo.url)
            return obj.header_logo.url
        return None


class SchoolConfigurationUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SchoolConfiguration
        fields = [
            'school_name',
            'school_short_name',
            'tagline',
            'address_line1',
            'address_line2',
            'city',
            'province',
            'zip_code',
            'country',
            'phone_number',
            'mobile_number',
            'email',
            'website',
            'logo',
            'header_logo',
            'receipt_header_text',
            'receipt_footer_text',
            'student_id_prefix',
            'current_academic_year',
            'facebook_url',
            'twitter_url',
            'instagram_url',
        ]