from rest_framework import viewsets, status

from rest_framework.decorators import action

from rest_framework.response import Response

from rest_framework.permissions import AllowAny, IsAuthenticated, BasePermission

from rest_framework.throttling import AnonRateThrottle

from rest_framework.authtoken.models import Token

from django.conf import settings

from django.contrib.auth import authenticate

from django.contrib.auth.models import User

from django.db.models import Q, Sum, Count, Max, DecimalField, Value

from django.db.models.functions import Lower, Coalesce

from django.db import IntegrityError

from uuid import uuid4

from django.shortcuts import get_object_or_404

from django.contrib.auth.password_validation import validate_password

from django.utils import timezone

from importlib import import_module

from django.core.exceptions import ObjectDoesNotExist

from django.core.exceptions import ValidationError as DjangoValidationError

import logging

from datetime import date, datetime

from decimal import Decimal, InvalidOperation

from openpyxl import load_workbook

import csv

import os

import io

from students.models import Student, StudentDocument, StudentData

from staff.models import StaffProfile

from dorm.models import DormBuilding, DormRoom, DormAssignment, DormPayment

from sales.models import Sale, SaleItem, Terminal, Disbursement, DailyCashReport

from products.models import Product

from tuition.models import TuitionPayment

from assessment.models import AssessmentType, StudentAssessment, AssessmentPayment

from tours.models import EducationalTour, TourEnrollment, TourPayment

from graduation.models import GraduationEvent, StudentGraduation, GraduationPayment

from payments.models import Payment

from tracks.models import Adviser, Strand, Course, Section

from school_pos.middleware import resolve_terminal

from campuses.permissions import (
    CampusScopedMixin, allowed_campus_ids, campus_ids_for_request, scope_queryset,
)

from campuses.rules import (
    enforce_payment_campus, find_campus, require_payment, resolve_payment_campus,
)

from campuses.levels import to_campus_level

from .student_import import (
    apply_section_placement as _apply_section_placement,
    canonical_grade_level as _canonical_grade_level,
    canonical_level_type as _canonical_level_type,
    clean_lrn as _clean_lrn,
    current_school_year as _current_school_year,
    match_course as _match_course,
    match_strand as _match_strand,
    parse_dob as _parse_dob,
    pick_section as _pick_section,
    placeholder_lrn as _placeholder_lrn,
    sections_named_in_file as _sections_named_in_file,
    sync_grade_label as _sync_grade_label,
)

from .student_import import (
    RECORD_FIELDS, build_preview, commit_records, extract_records, read_sheets,
)

from .serializers import (
    StudentSerializer,
    StudentDetailSerializer,
    StudentDocumentSerializer,
    StudentDataSerializer,
    StudentChargeSerializer,
    DormBuildingSerializer,
    DormRoomSerializer,
    DormAssignmentSerializer,
    DormPaymentSerializer,
    ProductSerializer,
    SaleSerializer,
    SaleCreateSerializer,
    TuitionPaymentSerializer,
    TuitionRecordSerializer,
    AssessmentTypeSerializer,
    StudentAssessmentSerializer,
    AssessmentPaymentSerializer,
    EducationalTourSerializer,
    TourEnrollmentSerializer,
    TourPaymentSerializer,
    GraduationEventSerializer,
    StudentGraduationSerializer,
    GraduationPaymentSerializer,
    TerminalSerializer,
    AdviserSerializer,
    DisbursementSerializer,
    DailyCashReportSerializer,
)

from school_pos.throttling import LoginRateThrottle

from school_pos.permissions import IsSuperUser, SuperUserDeleteMixin

logger = logging.getLogger(__name__)

_BULK_IMPORT_PROGRESS = {}

def _or_no(ref, date_value, fallback_id):
    """Use stored reference; fallback to OR-YYYY-NNNNN from date + id.

    Module level so both RevenueViewSet.list() and RevenueViewSet.report()
    can use it (it was previously nested inside list(), which made report()
    raise NameError).
    """
    if ref:
        return ref
    try:
        yr = date_value.year
    except Exception:
        yr = timezone.now().year
    return f"OR-{yr}-{int(fallback_id):05d}"

def _revenue_breakdowns(sources):
    """Aggregate filtered revenue querysets by campus and by level."""
    from collections import defaultdict

    by_campus = defaultdict(lambda: {"code": "", "name": "", "total": 0.0, "count": 0})
    by_level = defaultdict(lambda: {"level": "", "total": 0.0, "count": 0})
    for queryset, amount_field, level_field in sources:
        rows = queryset.values_list(
            "campus__code", "campus__name", level_field, amount_field
        )
        for code, name, level, amount in rows:
            value = float(amount or 0)
            campus_key = code or "UNASSIGNED"
            entry = by_campus[campus_key]
            entry["code"] = campus_key
            entry["name"] = name or "Unassigned"
            entry["total"] += value
            entry["count"] += 1
            level_key = to_campus_level(level) if level else "WALK-IN"
            item = by_level[level_key]
            item["level"] = level_key
            item["total"] += value
            item["count"] += 1
    return (
        sorted(by_campus.values(), key=lambda x: -x["total"]),
        sorted(by_level.values(), key=lambda x: -x["total"]),
    )

def _collect_daily_rows(user, start, end):
    """Group all money-in inside the clock window.

    Reads the same sources Revenue reads, so the daily report can never
    disagree with the register. A superuser's report covers the whole school
    day (every register); a staff report covers only their own recorded
    payments. `start` is exclusive, `end` inclusive: a payment recorded after
    a report was generated belongs to the next one. Dorm payments are skipped
    â€” no SPA flow creates them, so they carry no cashier attribution yet.
    """
    scope_all = bool(user and user.is_superuser)
    rows = {}

    def add(label, amount, source, count=1):
        if not amount:
            return
        row = rows.setdefault(
            label,
            {"description": label, "amount": 0.0, "count": 0, "source": source},
        )
        row["amount"] = round(row["amount"] + float(amount), 2)
        row["count"] = int(row.get("count") or 0) + int(count or 0)

    def sale_q(**kw):
        q = dict(kw)
        if not scope_all:
            q["sale__created_by"] = user
        return SaleItem.objects.filter(**q)

    items = sale_q(
        sale__created_at__gt=start,
        sale__created_at__lte=end,
    ).select_related("product")
    for item in items:
        name = (
            item.product.name
            if item.product
            else (item.custom_item_name or "").strip() or "Custom Item"
        )
        add(name, item.price * item.quantity, "POS", item.quantity or 1)

    def pay_q(qs, **kw):
        if not scope_all:
            kw["created_by"] = user
        return qs.filter(**kw)

    tuition_rows = pay_q(
        TuitionPayment.objects, created_at__gt=start, created_at__lte=end
    ).aggregate(s=Sum("amount"), c=Count("id"))
    add("Tuition Fees", tuition_rows["s"], "Tuition", tuition_rows["c"] or 0)

    for r in (
        pay_q(TourPayment.objects, created_at__gt=start, created_at__lte=end)
        .values("tour__name")
        .annotate(s=Sum("amount"), c=Count("id"))
    ):
        add(
            f"TOUR - {r['tour__name'] or 'Educational Tour'}", r["s"], "Tour", r["c"] or 0
        )

    for r in (
        pay_q(AssessmentPayment.objects, created_at__gt=start, created_at__lte=end)
        .values("assessment_type__name")
        .annotate(s=Sum("amount"), c=Count("id"))
    ):
        add(
            r["assessment_type__name"] or "Assessment",
            r["s"],
            "Assessment",
            r["c"] or 0,
        )

    for r in (
        pay_q(GraduationPayment.objects, created_at__gt=start, created_at__lte=end)
        .values("graduation_event__name")
        .annotate(s=Sum("amount"), c=Count("id"))
    ):
        add(
            f"Graduation - {r['graduation_event__name'] or 'Fee'}",
            r["s"],
            "Graduation",
            r["c"] or 0,
        )

    # Charge settlements and walk-in fees live on Payment rows, keyed by
    # payment_type (the charge's item name, e.g. "Type B - Bundled").
    for r in (
        pay_q(Payment.objects, created_at__gt=start, created_at__lte=end)
        .values("payment_type")
        .annotate(s=Sum("amount"), c=Count("id"))
    ):
        add(
            (r["payment_type"] or "").strip() or "Other Collections",
            r["s"],
            "Payment",
            r["c"] or 0,
        )

    return sorted(rows.values(), key=lambda r: r["description"].lower())


__all__ = ["InvalidOperation", 'Adviser', 'AdviserSerializer', 'AllowAny', 'AnonRateThrottle', 'AssessmentPayment', 'AssessmentPaymentSerializer', 'AssessmentType', 'AssessmentTypeSerializer', 'BasePermission', 'CampusScopedMixin', 'Coalesce', 'Count', 'Course', 'DailyCashReport', 'DailyCashReportSerializer', 'Decimal', 'DecimalField', 'Disbursement', 'DisbursementSerializer', 'DjangoValidationError', 'DormAssignment', 'DormAssignmentSerializer', 'DormBuilding', 'DormBuildingSerializer', 'DormPayment', 'DormPaymentSerializer', 'DormRoom', 'DormRoomSerializer', 'EducationalTour', 'EducationalTourSerializer', 'GraduationEvent', 'GraduationEventSerializer', 'GraduationPayment', 'GraduationPaymentSerializer', 'IntegrityError', 'IsAuthenticated', 'IsSuperUser', 'LoginRateThrottle', 'Lower', 'Max', 'ObjectDoesNotExist', 'Payment', 'Product', 'ProductSerializer', 'Q', 'RECORD_FIELDS', 'Response', 'Sale', 'SaleCreateSerializer', 'SaleItem', 'SaleSerializer', 'Section', 'StaffProfile', 'Strand', 'Student', 'StudentAssessment', 'StudentAssessmentSerializer', 'StudentChargeSerializer', 'StudentData', 'StudentDataSerializer', 'StudentDetailSerializer', 'StudentDocument', 'StudentDocumentSerializer', 'StudentGraduation', 'StudentGraduationSerializer', 'StudentSerializer', 'Sum', 'SuperUserDeleteMixin', 'Terminal', 'TerminalSerializer', 'Token', 'TourEnrollment', 'TourEnrollmentSerializer', 'TourPayment', 'TourPaymentSerializer', 'TuitionPayment', 'TuitionPaymentSerializer', 'TuitionRecordSerializer', 'User', 'Value', '_BULK_IMPORT_PROGRESS', '_apply_section_placement', '_canonical_grade_level', '_canonical_level_type', '_clean_lrn', '_collect_daily_rows', '_current_school_year', '_match_course', '_match_strand', '_or_no', '_parse_dob', '_pick_section', '_placeholder_lrn', '_revenue_breakdowns', '_sections_named_in_file', '_sync_grade_label', 'action', 'allowed_campus_ids', 'authenticate', 'build_preview', 'campus_ids_for_request', 'commit_records', 'csv', 'date', 'datetime', 'enforce_payment_campus', 'extract_records', 'find_campus', 'get_object_or_404', 'import_module', 'io', 'load_workbook', 'logger', 'logging', 'os', 'read_sheets', 'require_payment', 'resolve_payment_campus', 'resolve_terminal', 'scope_queryset', 'settings', 'status', 'timezone', 'to_campus_level', 'uuid4', 'validate_password', 'viewsets']
