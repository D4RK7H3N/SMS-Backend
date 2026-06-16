from rest_framework import serializers
from .models import Dropout


class DropoutSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    lrn = serializers.CharField(source='student.lrn', read_only=True)
    level_type = serializers.CharField(source='student.level_type', read_only=True)
    section = serializers.CharField(source='student.section', read_only=True)
    track_strand = serializers.CharField(source='student.track_strand', read_only=True)
    enrollment_status = serializers.CharField(source='student.enrollment_status', read_only=True)

    class Meta:
        model = Dropout
        fields = [
            'id',
            'student',
            'student_name',
            'lrn',
            'level_type',
            'section',
            'track_strand',
            'enrollment_status',
            'dropout_date',
            'reason',
            'notes',
            'recorded_by',
            'created_at',
            'updated_at',
        ]

    def get_student_name(self, obj):
        return f"{obj.student.first_name} {obj.student.last_name}"