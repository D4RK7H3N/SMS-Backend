from rest_framework import serializers

from .models import Campus, CampusLevel


class CampusLevelSerializer(serializers.ModelSerializer):
    class Meta:
        model = CampusLevel
        fields = ["level", "can_enroll", "can_collect_payments"]


class CampusSerializer(serializers.ModelSerializer):
    levels = CampusLevelSerializer(many=True, read_only=True)

    class Meta:
        model = Campus
        fields = ["id", "name", "code", "address", "is_active", "levels"]
