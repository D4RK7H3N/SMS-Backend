from .views_base import *  # noqa: F401,F403

class StudentViewSet(CampusScopedMixin, SuperUserDeleteMixin, viewsets.ModelViewSet):
    """Student CRUD operations"""

    queryset = Student.objects.all()
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        # Alphabetical, like a school roster. A case-insensitive sort so a
        # surname that starts with a small letter still lands with its
        # neighbours, and -id as the final tiebreaker so PageNumberPagination
        # cannot return inconsistent pages (it warns and can repeat or skip
        # rows on an unordered queryset).
        #
        # The totals are annotated and the relations pulled in with one query
        # each: the serializer used to run four extra queries PER STUDENT, so
        # a 700-student roster cost about 3,000 queries and seven seconds.
        queryset = (
            Student.objects.all()
            .select_related("strand__track", "enrollment_data", "course_fk")
            .annotate(
                _total_paid=Coalesce(
                    Sum("tuition_payments__amount"),
                    Value(Decimal("0")),
                    output_field=DecimalField(),
                ),
                _last_tuition_date=Max("tuition_payments__date"),
                _last_payment_date=Max("payments__created_at"),
            )
            .order_by(
                Lower("last_name"), Lower("first_name"), Lower("middle_name"), "-id"
            )
        )

        # Check if we should include dropout/inactive students
        include_inactive = (
            self.request.query_params.get("include_inactive", "false").lower() == "true"
        )

        # Hide inactive students from the LIST endpoint only. Applying this to
        # every action broke get_object(): retrieve/update/partial_update on a
        # dropout returned 404 "No Student matches the given query.", so
        # editing a dropout record failed.
        if self.action == "list" and not include_inactive:
            queryset = queryset.exclude(
                status__in=["Drop-out", "Inactive", "Transferred"]
            )

        # Also filter by search if provided
        search = self.request.query_params.get("search", "")
        if search:
            queryset = queryset.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(lrn__icontains=search)
            )

        return scope_queryset(queryset, self.request.user)

    def get_serializer_class(self):
        if self.action == "retrieve":
            return StudentDetailSerializer
        return StudentSerializer

    def perform_update(self, serializer):
        """Override update to keep current_grade_level in sync with shs_grade/college_year and tracking graduation status"""
        instance = serializer.instance

        old_shs_grade = instance.shs_grade
        old_college_year = instance.college_year
        old_enrollment_status = getattr(instance, 'enrollment_status', None)
        old_section = (instance.section or "").strip()

        student = serializer.save()

        # Some clients (e.g. the Students edit form) send `current_grade_level`
        # instead of the raw grade columns. That field is not writable on the
        # serializer, so it was being dropped and current_grade_level was then
        # recomputed from the stale shs_grade/college_year - silently undoing
        # the change the user just made. Mirror the incoming label onto the raw
        # columns so the derived value below reflects the requested grade.
        try:
            incoming_grade = self.request.data.get("current_grade_level")
        except Exception:
            incoming_grade = None
        if incoming_grade:
            import re as _re

            # Unanchored: the label is usually "Grade 12" (number is not the
            # first character) or "1st Year Bundled" (number is).
            m = _re.search(r"(\d+)", str(incoming_grade))
            if m:
                num = m.group(1)
                if _re.search(r"year", str(incoming_grade), _re.IGNORECASE):
                    student.college_year = num
                    if student.level_type == "SHS":
                        student.shs_grade = None
                else:
                    student.shs_grade = num
                    if student.level_type in ("BUN", "COL"):
                        student.college_year = None

        new_shs_grade = student.shs_grade
        new_college_year = student.college_year
        new_enrollment_status = getattr(student, 'enrollment_status', None)

        # A student who moves to another section moves with that section's
        # strand and year level. The edit form always sends the grade it
        # happens to show, so the section decides whenever the section
        # changed - otherwise a transfer could leave the roster and the
        # strand contradicting each other.
        new_section = (student.section or "").strip()
        if new_section and new_section != old_section:
            from tracks.models import Section as SectionModel

            section_obj = SectionModel.objects.filter(name=new_section).first()
            if section_obj is not None:
                _apply_section_placement(student, section_obj)
                _sync_grade_label(student)
                from django.utils import timezone as _tz

                student.section_assigned_by = (
                    self.request.user.get_full_name()
                    or getattr(self.request.user, "username", "")
                    or None
                )
                student.section_assigned_at = _tz.now()
                student.save(
                    update_fields=[
                        "strand",
                        "track_strand",
                        "level_type",
                        "shs_grade",
                        "college_year",
                        "current_grade_level",
                        "section_assigned_by",
                        "section_assigned_at",
                    ]
                )
                new_shs_grade = student.shs_grade
                new_college_year = student.college_year

        try:
            if student.level_type == "SHS":
                if new_shs_grade == "12":
                    student.current_grade_level = "Grade 12"
                elif new_shs_grade == "11":
                    student.current_grade_level = "Grade 11"
                elif new_shs_grade:
                    student.current_grade_level = f"Grade {new_shs_grade}"
                else:
                    # No SHS grade set (e.g. switched to a year level):
                    # leave the existing value alone rather than writing
                    # "Grade None".
                    student.current_grade_level = (
                        student.current_grade_level or "N/A"
                    )

                if old_enrollment_status != "Graduated" and new_enrollment_status == "Graduated":
                    pass
            elif student.level_type in ("BUN", "COL"):
                if new_college_year == "1":
                    student.current_grade_level = "1st Year Bundled" if student.level_type == "BUN" else "College 1st Year"
                elif new_college_year == "2":
                    student.current_grade_level = "2nd Year Bundled" if student.level_type == "BUN" else "College 2nd Year"
                elif new_college_year in ("3", "4"):
                    ordinal = "3rd" if new_college_year == "3" else "4th"
                    student.current_grade_level = f"College {ordinal} Year"

            if (student.level_type == "SHS"
                and old_shs_grade != new_shs_grade
                and new_shs_grade in ("11", "12")
            ) or (student.level_type in ("BUN", "COL")
                  and old_college_year != new_college_year
                  and new_college_year in ("1", "2", "3", "4")
            ):
                old_level = f"Grade {old_shs_grade}" if student.level_type == "SHS" else (
                    "1st Year Bundled" if old_college_year == "1" else
                    "2nd Year Bundled" if old_college_year == "2" else
                    "College 3rd Year" if old_college_year == "3" else
                    "College 4th Year" if old_college_year == "4" else None
                )

            custom = student.custom_tuition_fee or 0
            if custom > 0:
                total_paid = sum(
                    float(p.amount or 0)
                    for p in student.tuition_payments.all()
                )
                new_balance = float(custom) - total_paid
                if new_balance < 0:
                    new_balance = 0
                student.tuition_balance = new_balance

            student.save()
        except Exception as e:
            logger.exception(
                "Error syncing current_grade_level/tuition_balance "
                "for student_id=%s exc=%s",
                getattr(student, "id", None),
                type(e).__name__,
            )

        try:
            if student.level_type == "SHS":
                if old_shs_grade == "11" and student.shs_grade == "12":
                    current_balance = (
                        Decimal(str(student.tuition_balance))
                        if student.tuition_balance
                        else Decimal("0")
                    )
                    was_payee = current_balance > 0 or (
                        hasattr(student, "tuition_fee")
                        and student.tuition_fee
                        and student.tuition_fee > 0
                    )
                    # Promotion no longer invents a fee. The student's own
                    # custom_tuition_fee is carried forward; tuition for the new
                    # year is set explicitly on the student record.
                    if was_payee and student.custom_tuition_fee:
                        student.tuition_balance = (
                            Decimal(str(student.custom_tuition_fee))
                            - sum(
                                Decimal(str(p.amount or 0))
                                for p in student.tuition_payments.all()
                            )
                        )
                        if student.tuition_balance < 0:
                            student.tuition_balance = Decimal("0")
                    student.enrollment_status = "Continuing"
                    student.save()
            elif student.level_type == "BUN":
                if old_college_year == "1" and student.college_year == "2":
                    current_balance = (
                        Decimal(str(student.tuition_balance))
                        if student.tuition_balance
                        else Decimal("0")
                    )
                    was_payee = current_balance > 0 or (
                        hasattr(student, "tuition_fee")
                        and student.tuition_fee
                        and student.tuition_fee > 0
                    )
                    # Promotion no longer invents a fee (see SHS branch above).
                    if was_payee and student.custom_tuition_fee:
                        student.tuition_balance = (
                            Decimal(str(student.custom_tuition_fee))
                            - sum(
                                Decimal(str(p.amount or 0))
                                for p in student.tuition_payments.all()
                            )
                        )
                        if student.tuition_balance < 0:
                            student.tuition_balance = Decimal("0")
                    student.enrollment_status = "Continuing"
                    student.save()
            elif student.level_type == "COL":
                if old_college_year != student.college_year and student.college_year in ("2", "3", "4"):
                    student.enrollment_status = "Continuing"
                    student.save()
        except Exception as e:
            logger.exception(
                "Error auto-updating tuition during promotion exc=%s",
                type(e).__name__,
            )

    @action(detail=True, methods=["post"])
    def upload_document(self, request, pk=None):
        """Upload document for student"""
        student = self.get_object()
        file = request.FILES.get("file")
        document_type = request.data.get("document_type")

        if not file or not document_type:
            return Response(
                {"error": "file and document_type required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Check file size (10MB limit)
        if file.size > 10 * 1024 * 1024:
            return Response(
                {"error": "File size exceeds 10MB limit"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Check for duplicate document type
        existing = StudentDocument.objects.filter(
            student=student, document_type=document_type
        ).first()

        if existing:
            # Check if the file is actually different
            if existing.file and existing.file.name == file.name:
                return Response(
                    {
                        "error": f'Document of type "{document_type}" already exists for this student with the same filename. Please upload a different file.'
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Replace existing document
            existing.file = file
            existing.description = request.data.get("description", "")
            existing.save()
            return Response(
                StudentDocumentSerializer(existing).data, status=status.HTTP_200_OK
            )

        document = StudentDocument.objects.create(
            student=student,
            document_type=document_type,
            file=file,
            description=request.data.get("description", ""),
        )

        return Response(
            StudentDocumentSerializer(document).data, status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=["get"])
    def documents(self, request, pk=None):
        """Get all documents for student"""
        student = self.get_object()
        documents = student.documents.all()
        serializer = StudentDocumentSerializer(documents, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["get", "put"])
    def enrollment_data(self, request, pk=None):
        """Get or update enrollment data"""
        student = self.get_object()
        enrollment_data, _ = StudentData.objects.get_or_create(student=student)

        if request.method == "PUT":
            serializer = StudentDataSerializer(
                enrollment_data, data=request.data, partial=True
            )
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        serializer = StudentDataSerializer(enrollment_data)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def search(self, request):
        """Search students by LRN, name, or email"""
        query = request.query_params.get("q", "")

        if not query:
            return Response(
                {"error": "q parameter required"}, status=status.HTTP_400_BAD_REQUEST
            )

        students = Student.objects.filter(
            Q(lrn__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
        )

        serializer = StudentSerializer(students, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def statistics(self, request):
        """Get student statistics"""
        campus_ids = campus_ids_for_request(request)
        students = Student.objects.filter(campus_id__in=campus_ids)
        total_students = students.count()

        # Safe query for enrollment_status
        active_students = (
            students.filter(enrollment_status="Active").count()
            if hasattr(Student, "enrollment_status")
            else 0
        )

        active_dorm = DormAssignment.objects.filter(
            status="Active", student__campus_id__in=campus_ids
        ).count()

        # Safe query for tuition_balance
        total_balance = (
            students.aggregate(Sum("tuition_balance"))["tuition_balance__sum"]
            or 0
        )

        return Response(
            {
                "total_students": total_students,
                "active_students": active_students,
                "active_dorm_students": active_dorm,
                "total_balance": float(total_balance),
            }
        )

    @action(detail=False, methods=["get"])
    def dropouts(self, request):
        """Get all dropout students"""
        dropouts = Student.objects.filter(status="Drop-out")
        serializer = StudentSerializer(dropouts, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def inactive(self, request):
        """Get all inactive students"""
        inactive = Student.objects.filter(status="Inactive")
        serializer = StudentSerializer(inactive, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def transferred(self, request):
        """Get all transferred students"""
        transferred = Student.objects.filter(status="Transferred")
        serializer = StudentSerializer(transferred, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def dropouts_inactive(self, request):
        """Get all dropout, inactive and transferred students"""
        students = Student.objects.filter(
            status__in=["Drop-out", "Inactive", "Transferred"]
        )
        serializer = StudentSerializer(students, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def mark_dropout(self, request, pk=None):
        """Mark a student as dropout"""
        from django.utils import timezone
        from dropouts.models import Dropout as DropoutRecord

        student = self.get_object()
        reason = request.data.get("reason", "")

        student.status = "Drop-out"
        student.save()

        # Keep the Dropout record in sync with Student.status. Previously only
        # the status flag was set, so /api/dropouts/ and the dropout statistics
        # endpoint stayed empty and the two sources of truth disagreed.
        DropoutRecord.objects.update_or_create(
            student=student,
            defaults={
                "dropout_date": request.data.get("dropout_date")
                or timezone.now().date(),
                # Reinstatement keeps the row for history rather than deleting
                # it, and Dropout.student is OneToOne, so a student who leaves
                # again reuses the same row. Without resetting these the record
                # would stay 'reinstated': invisible in the dropouts list and
                # still promotable, while Student.status said 'Drop-out'.
                "status": "confirmed",
                "reinstated_at": None,
                # Capture where they were at the time, before any later edits.
                "last_grade_level": (
                    request.data.get("last_grade_level")
                    or student.current_grade_level
                    or None
                ),
                "last_section": request.data.get("last_section") or student.section or None,
                "reason": reason,
                "notes": request.data.get("notes") or None,
                "recorded_by": request.user.get_full_name()
                or request.user.username,
            },
        )

        return Response(
            {
                "success": True,
                "message": f"Student {student.lrn} marked as dropout",
                "reason": reason,
            }
        )

    @action(detail=True, methods=["post"])
    def reinstate(self, request, pk=None):
        """Reinstate a dropout student"""
        from django.utils import timezone as _tz
        from dropouts.models import Dropout as DropoutRecord

        student = self.get_object()

        student.status = "Active"
        student.save()

        # Flag the record as reinstated instead of deleting it. Deleting threw
        # away the dropout history and made it impossible to tell a former
        # dropout from a current one. A reinstated record no longer blocks
        # promotion.
        DropoutRecord.objects.filter(student=student).update(
            status="reinstated", reinstated_at=_tz.now()
        )

        return Response(
            {
                "success": True,
                "message": f"Student {student.lrn} reinstated successfully",
            }
        )

    @action(detail=False, methods=["post"])
    def bulk_assign_section(self, request):
        """Bulk-assign section (and track/strand) to a cohort of students.

        Two-phase by design: call with `dry_run: true` to get the preview and
        per-student verdicts, then repeat with the chosen ids to apply. The apply
        runs in a single transaction so a partial bulk assignment cannot happen.
        """
        from django.db import transaction
        from django.utils import timezone
        from tracks.models import Section as SectionModel

        level_type = (request.data.get("level_type") or "").strip()
        grade_level = (request.data.get("grade_level") or "").strip()
        track = (request.data.get("track") or "").strip()
        strand = (request.data.get("strand") or "").strip()
        # Back-compat: older callers sent one combined track_strand string.
        track_strand = (request.data.get("track_strand") or "").strip()
        if not strand and not track:
            strand = track_strand
        target_section = (request.data.get("section") or "").strip()
        include_dropouts = str(request.data.get("include_dropouts", "")).lower() in (
            "true",
            "1",
            "yes",
        )
        dry_run = str(request.data.get("dry_run", "true")).lower() in ("true", "1", "yes")

        if not level_type or not grade_level or not (track or strand):
            return Response(
                {
                    "error": "level_type, grade_level and a track/strand are all required"
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # --- build the cohort ---
        qs = Student.objects.all()
        qs = qs.filter(level_type=level_type)

        # Grade can be given as a human label ("Grade 11") or the raw column
        # value ("11" / "1" / "2"). Accept both, and fall back to
        # current_grade_level so a student whose raw column drifted still
        # matches the label shown in the UI.
        raw = grade_level
        m = __import__("re").match(r"(\d+)", raw)
        grade_q = Q()
        if m:
            num = m.group(1)
            grade_q = Q(shs_grade=num, college_year=num)
            grade_q |= Q(current_grade_level__iexact=raw)
        else:
            grade_q = Q(current_grade_level__iexact=raw)
        qs = qs.filter(grade_q)

        # Track and Strand are separate concepts: pick the track, then the
        # strand under it. Student.track_strand is unreliable (it holds a
        # strand code for some rows, a display name for others, and nothing
        # for a few), so prefer the strand FK and fall back to matching the
        # stored string against strand code AND name.
        from tracks.models import Strand as StrandModel, Track as TrackModel

        strand_q = Q()
        strand_obj = None

        if strand:
            # Accept a strand id, its code, or its name.
            if str(strand).isdigit():
                strand_obj = StrandModel.objects.filter(pk=int(strand)).first()
            if strand_obj is None:
                strand_obj = StrandModel.objects.filter(code__iexact=strand).first()
            if strand_obj is None:
                strand_obj = StrandModel.objects.filter(name__iexact=strand).first()

            if strand_obj is not None:
                if track:
                    # The strand must belong to the chosen track.
                    track_obj = TrackModel.objects.filter(
                        Q(pk=int(track)) | Q(code__iexact=track) | Q(name__iexact=track)
                    ).first() if str(track).isdigit() else (
                        TrackModel.objects.filter(
                            Q(code__iexact=track) | Q(name__iexact=track)
                        ).first()
                    )
                    if track_obj is None or strand_obj.track_id != track_obj.pk:
                        return Response(
                            {"error": f"Strand '{strand}' does not belong to track '{track}'."},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                strand_q = Q(strand=strand_obj.pk)
                strand_q |= Q(track_strand__iexact=strand_obj.name)
                strand_q |= Q(track_strand__iexact=strand_obj.code)
            else:
                strand_q = Q(strand__name__iexact=strand) | Q(track_strand__iexact=strand)

        if track:
            if str(track).isdigit():
                track_q = Q(strand__track_id=int(track))
            else:
                track_q = (
                    Q(strand__track__code__iexact=track)
                    | Q(strand__track__name__iexact=track)
                    | Q(track_strand__iexact=track)
                )
            strand_q = strand_q & track_q if strand else track_q

        if strand_q:
            qs = qs.filter(strand_q)

        if not include_dropouts:
            qs = qs.exclude(status__in=["Drop-out", "Inactive", "Transferred"])

        candidates = list(
            qs.order_by("last_name", "first_name").values(
                "id",
                "first_name",
                "last_name",
                "lrn",
                "section",
                "track_strand",
                "status",
                "current_grade_level",
            )
        )

        # --- dry run: report only, no writes ---
        if dry_run:
            if not target_section:
                return Response(
                    {
                        "error": "section is required to build the preview",
                        "count": len(candidates),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            moving, staying = [], []
            for s in candidates:
                row = dict(s)
                row["already_in_target"] = (s["section"] or "").strip() == target_section
                (staying if row["already_in_target"] else moving).append(row)
            return Response(
                {
                    "dry_run": True,
                    "count": len(candidates),
                    "moving": moving,
                    "staying": staying,
                    "excluded_dropouts": (
                        Student.objects.filter(
                            level_type=level_type, status__in=["Drop-out", "Inactive", "Transferred"]
                        ).count()
                    ),
                }
            )

        # --- apply ---
        if not target_section:
            return Response(
                {"error": "section is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ids = request.data.get("student_ids")
        if ids is None:
            ids = [s["id"] for s in candidates]
        else:
            try:
                ids = [int(i) for i in ids]
            except (TypeError, ValueError):
                return Response(
                    {"error": "student_ids must be a list of integers"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # The section must already exist, otherwise StudentsPage (which groups
        # by section name) will not find it. Compare case-insensitively.
        known = set(
            SectionModel.objects.values_list("name", flat=True).distinct()
        )
        known_lower = {str(n).strip().lower() for n in known}
        if target_section.strip().lower() not in known_lower:
            return Response(
                {
                    "error": f"Section '{target_section}' does not exist. Create it first.",
                    "known_sections": sorted(str(n) for n in known),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        actor = (
            request.user.get_full_name() or request.user.username
            if request.user and request.user.is_authenticated
            else "unknown"
        )
        now = timezone.now()

        # The track/strand above only selects WHICH students move. The target
        # section then decides their strand and year level - it has one of
        # each, and a section whose strand contradicts its students is the
        # thing the class lists and the SOA read from.
        target_obj = None
        try:
            from tracks.models import Section as SectionModel

            target_obj = SectionModel.objects.filter(name=target_section).first()
        except Exception:
            target_obj = None

        # What to write into the free-text Student.track_strand column. Prefer
        # the target section's strand, then the strand that was selected.
        strand_label = ""
        if target_obj is not None and target_obj.strand_id:
            strand_label = target_obj.strand.name
        elif strand:
            strand_label = (
                (strand_obj.name if strand_obj is not None else strand) or ""
            ).strip()
        elif track:
            strand_label = track
        # Rows whose stored value already equals the strand code should be
        # considered unchanged, so compare against both forms.
        acceptable_labels = {strand_label}
        if strand_obj is not None:
            acceptable_labels.update({strand_obj.name, strand_obj.code})
        if target_obj is not None and target_obj.strand_id:
            acceptable_labels.update({target_obj.strand.name, target_obj.strand.code})

        # Only touch students in the cohort, so a crafted id list cannot reach
        # students outside the selected track/grade.
        scoped = qs.filter(id__in=ids)

        with transaction.atomic():
            updated = 0
            for student in scoped:
                # Skip no-op writes so already-correct rows are not churned.
                if (
                    (student.section or "").strip() == target_section
                    and (student.track_strand or "").strip() in acceptable_labels
                    and (
                        target_obj is None
                        or not target_obj.strand_id
                        or student.strand_id == target_obj.strand_id
                    )
                ):
                    continue
                student.section = target_section
                if target_obj is not None:
                    _apply_section_placement(student, target_obj)
                    _sync_grade_label(student)
                student.track_strand = strand_label
                if target_obj is None and strand_obj is not None:
                    student.strand = strand_obj
                student.section_assigned_by = actor
                student.section_assigned_at = now
                student.save(
                    update_fields=[
                        "section",
                        "track_strand",
                        "strand",
                        "level_type",
                        "shs_grade",
                        "college_year",
                        "current_grade_level",
                        "section_assigned_by",
                        "section_assigned_at",
                    ]
                )
                updated += 1

        return Response(
            {
                "success": True,
                "dry_run": False,
                "requested": len(ids),
                "updated": updated,
                "skipped_no_change": len(ids) - updated,
                "section": target_section,
                "track": track,
                "strand": strand_label,
                "assigned_by": actor,
            }
        )

    @action(detail=False, methods=["get"])
    def settlement_context(self, request):
        """Everything the cashier settlement panel needs for one student.

        Returns the student record plus their outstanding charges and balances
        so the left column renders from a single request instead of several.
        """
        from payments.models import StudentCharge as Charge

        try:
            student_id = int(request.query_params.get("student_id", ""))
        except (TypeError, ValueError):
            return Response(
                {"error": "student_id is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        student = get_object_or_404(Student, id=student_id)

        charges = []
        item_total = 0
        for c in Charge.objects.filter(student=student).exclude(status="paid").order_by("id"):
            total = float(c.unit_price or 0) * int(c.qty or 1)
            balance = total - float(c.amount_paid or 0)
            if balance <= 0:
                continue
            item_total += balance
            charges.append({
                "id": c.id,
                "item_name": c.item_name,
                "description": c.notes or "",
                "unit_price": float(c.unit_price or 0),
                "qty": int(c.qty or 1),
                "amount_paid": float(c.amount_paid or 0),
                "balance": round(balance, 2),
                "status": c.status,
                "source": c.source,
            })

        tuition_balance = float(student.tuition_balance or 0)

        # The cashier settles tuition through the tuition endpoint, which takes
        # the running total to bring the account up to rather than the amount
        # taken now. It needs the fee and what has already been paid, so both
        # are published here. paid is summed from the payment rows rather than
        # read off Student.tuition_balance, which is a denormalised cache and
        # can drift from the rows that Revenue and the SOA actually read.
        from django.db.models import Sum as _Sum
        tuition_paid = float(
            TuitionPayment.objects.filter(student=student)
            .aggregate(_s=_Sum("amount"))["_s"] or 0
        )
        tuition_fee = float(student.custom_tuition_fee or 0) or round(tuition_paid + tuition_balance, 2)

        # The tuition figure the cashier sees must come from the same rows
        # Revenue and the SOA read. When a fee is configured the due amount is
        # fee minus what the rows say has been paid; the cache is trusted only
        # when no fee is set, in which case fee - paid collapses to it anyway.
        # Returning the raw cache here is what made the Tuition line read
        # 0.00 for students whose balance was never written back to.
        if student.custom_tuition_fee:
            tuition_due = round(max(tuition_fee - tuition_paid, 0.0), 2)
        else:
            tuition_due = tuition_balance
        # Tuition source charges are excluded from the item total because
        # tuition_due already accounts for money taken.
        outstanding = round(item_total + tuition_due, 2)

        # Unpaid assessment fees are payable at the register just like any
        # other charge, so the cashier can settle them together with tuition.
        from assessment.models import StudentAssessment as _StudentAssessment

        assessment_rows = (
            _StudentAssessment.objects.filter(student=student, balance__gt=0)
            .select_related("assessment_type")
            .order_by("id")
        )
        unpaid_assessments = [
            {
                "id": a.id,
                "name": a.assessment_type.name,
                "code": a.assessment_type.code,
                "total_fee": float(a.total_fee or 0),
                "amount_paid": float(a.amount_paid or 0),
                "balance": float(a.balance or 0),
                "status": a.status,
            }
            for a in assessment_rows
        ]
        assessment_balance = round(
            sum(a["balance"] for a in unpaid_assessments), 2
        )
        outstanding = round(outstanding + assessment_balance, 2)

        # Per-term tuition breakdown, so the cashier can show what the fee
        # is made of without opening another page. OneToOne, so it is simply
        # absent for students who have no breakdown row yet.
        breakdown_payload = None
        try:
            bd = student.tuition_breakdown
            breakdown_payload = {
                "academic_year": bd.academic_year,
                "terms": [
                    {"label": "1st Term", "amount": float(bd.first_term or 0)},
                    {"label": "2nd Term", "amount": float(bd.second_term or 0)},
                    {"label": "3rd Term", "amount": float(bd.third_term or 0)},
                    {"label": "Final Term", "amount": float(bd.final_term or 0)},
                ],
                "total": float(bd.total),
            }
        except ObjectDoesNotExist:
            pass

        serializer = StudentSerializer(student, context={"request": request})
        return Response({
            "student": serializer.data,
            "unpaid_charges": charges,
            "unpaid_assessments": unpaid_assessments,
            "tuition_breakdown": breakdown_payload,
            "totals": {
                "item_total": round(item_total, 2),
                # Authoritative tuition due (fee - paid from the rows), not the
                # raw cache - see the comment above.
                "tuition_balance": tuition_due,
                "assessment_balance": assessment_balance,
                "outstanding": outstanding,
                "tuition_fee": round(tuition_fee, 2),
                "tuition_paid": round(tuition_paid, 2),
            },
        })

    @action(detail=False, methods=["get"])
    def promotion_preview(self, request):
        """Preview students eligible for promotion"""
        promote_type = request.query_params.get("type", "all")

        # "Already graduated" must be judged by a real StudentGraduation
        # record, not by Student.enrollment_status. Bulk promote sets that
        # string to "Graduated" without creating a graduation record, which
        # hid every Grade 12 student from this page even though they are
        # still sitting in Grade 12.
        from graduation.models import StudentGraduation as StudentGraduationRec
        not_graduated = ~Q(
            id__in=StudentGraduationRec.objects.values("student_id")
        )

        # Dropouts are never promoted. Judged by BOTH the Dropout record and
        # Student.status, because the two were allowed to drift apart (a
        # student could carry a dropout record while status stayed "Active").
        not_dropped_out = (
            ~Q(dropout_record__status="confirmed")
            & ~Q(status__iexact="Drop-out")
        )
        # Dropouts are stored as Inactive so they remain visible on the student
        # list, so status alone is not enough - the Dropout record is the
        # authority. Only Active students are ever promotable.
        not_inactive = ~Q(status__in=["Inactive", "Drop-out", "Transferred"])

        preview = {
            "shs_grade_11": [],
            "shs_grade_12": [],
            "bundled_year_1": [],
            "bundled_year_2": [],
        }
        excluded_dropouts = {
            "shs_grade_11": [],
            "shs_grade_12": [],
            "bundled_year_1": [],
            "bundled_year_2": [],
        }
        fields = ("id", "first_name", "last_name", "lrn", "section", "track_strand")
        graduated_qs = StudentGraduationRec.objects.values("student_id")

        if promote_type in ["shs", "all"]:
            grade_11 = Student.objects.filter(
                Q(level_type="SHS", shs_grade="11") |
                Q(current_grade_level="Grade 11"),
                not_graduated,
                not_dropped_out,
                not_inactive,
            ).values(*fields)
            preview["shs_grade_11"] = list(grade_11)
            excluded_dropouts["shs_grade_11"] = list(
                Student.objects.filter(
                    Q(level_type="SHS", shs_grade="11") |
                    Q(current_grade_level="Grade 11"),
                    not_graduated,
                ).exclude(id__in=[s["id"] for s in preview["shs_grade_11"]])
                .values(*fields)
            )

            grade_12 = Student.objects.filter(
                Q(level_type="SHS", shs_grade="12") |
                Q(current_grade_level="Grade 12"),
                not_graduated,
                not_dropped_out,
                not_inactive,
            ).values(*fields)
            preview["shs_grade_12"] = list(grade_12)
            excluded_dropouts["shs_grade_12"] = list(
                Student.objects.filter(
                    Q(level_type="SHS", shs_grade="12") |
                    Q(current_grade_level="Grade 12"),
                    not_graduated,
                ).exclude(id__in=[s["id"] for s in preview["shs_grade_12"]])
                .values(*fields)
            )

        if promote_type in ["bundled", "all"]:
            year_1 = Student.objects.filter(
                Q(level_type="BUN", college_year="1") |
                Q(current_grade_level="1st Year Bundled") |
                Q(current_grade_level="1st Year Tesda Accredited"),
                not_graduated,
                not_dropped_out,
                not_inactive,
            ).values(*fields)
            preview["bundled_year_1"] = list(year_1)
            excluded_dropouts["bundled_year_1"] = list(
                Student.objects.filter(
                    Q(level_type="BUN", college_year="1") |
                    Q(current_grade_level="1st Year Bundled") |
                    Q(current_grade_level="1st Year Tesda Accredited"),
                    not_graduated,
                ).exclude(id__in=[s["id"] for s in preview["bundled_year_1"]])
                .values(*fields)
            )

            year_2 = Student.objects.filter(
                Q(level_type="BUN", college_year="2") |
                Q(current_grade_level="2nd Year Bundled") |
                Q(current_grade_level="2nd Year Tesda Accredited"),
                not_graduated,
                not_dropped_out,
                not_inactive,
            ).values(*fields)
            preview["bundled_year_2"] = list(year_2)
            excluded_dropouts["bundled_year_2"] = list(
                Student.objects.filter(
                    Q(level_type="BUN", college_year="2") |
                    Q(current_grade_level="2nd Year Bundled") |
                    Q(current_grade_level="2nd Year Tesda Accredited"),
                    not_graduated,
                ).exclude(id__in=[s["id"] for s in preview["bundled_year_2"]])
                .values(*fields)
            )

        # Group each cohort by section so the page can drill into sections
        # instead of offering only an all-or-nothing cohort action.
        by_section = {}
        for cohort, students in preview.items():
            grouped = {}
            for student in students:
                name = (student.get("section") or "").strip() or "Unassigned"
                grouped.setdefault(name, []).append(student)
            by_section[cohort] = [
                {"section": name, "count": len(rows), "students": rows}
                for name, rows in sorted(grouped.items())
            ]

        return Response(
            {
                "preview": preview,
                "by_section": by_section,
                "excluded_dropouts": excluded_dropouts,
                # Students who already ran through promotion. Surfaced so the
                # page can explain an empty list instead of looking broken.
                "already_promoted": {
                    "shs_grade_12": list(
                        Student.objects.filter(
                            Q(level_type="SHS", shs_grade="12")
                            | Q(current_grade_level="Grade 12"),
                            id__in=graduated_qs,
                        ).values(
                            "id", "first_name", "last_name", "lrn", "section",
                            "track_strand", "enrollment_status", "current_grade_level",
                        )
                    ),
                    "bundled_year_2": list(
                        Student.objects.filter(
                            Q(level_type="BUN", college_year="2")
                            | Q(current_grade_level__icontains="2nd Year"),
                            id__in=graduated_qs,
                        ).values(
                            "id", "first_name", "last_name", "lrn", "section",
                            "track_strand", "enrollment_status", "current_grade_level",
                        )
                    ),
                },
                "counts": {
                    "shs_grade_11_to_12": len(preview["shs_grade_11"]),
                    "shs_grade_12_to_graduate": len(preview["shs_grade_12"]),
                    "bundled_year_1_to_2": len(preview["bundled_year_1"]),
                    "bundled_year_2_to_graduate": len(preview["bundled_year_2"]),
                },
                # How many students are enrolled at all. Without it the page
                # cannot tell "there is nobody to promote" apart from
                # "everybody is already at their current year level".
                "total_enrolled": Student.objects.filter(
                    not_dropped_out, not_inactive
                ).count(),
            }
        )

    @action(detail=False, methods=["post"])
    def promote_students(self, request):
        """Promote students to next year level"""
        from graduation.models import StudentGraduation as StudentGraduationRec

        promote_type = request.data.get("type", "all")
        promoted_count = 0
        graduated_count = 0

        # Same rule as promotion_preview: graduation is judged by an actual
        # StudentGraduation record, not the enrollment_status string. Using the
        # string made Promote a silent no-op for anyone bulk-promoted before.
        not_graduated = ~Q(
            id__in=StudentGraduationRec.objects.values("student_id")
        )

        # Never promote a dropout - judged by both the Dropout record and
        # status, since those two can disagree.
        not_dropped_out = (
            ~Q(dropout_record__status="confirmed")
            & ~Q(status__iexact="Drop-out")
        )
        # Only Active students are ever promotable (see preview for why).
        not_inactive = ~Q(status__in=["Inactive", "Drop-out", "Transferred"])

        # Optional section scope, so the page can promote one section at a time
        # instead of only a whole cohort. Empty/absent means the whole cohort.
        section = (request.data.get("section") or "").strip()

        def scoped(qs):
            if section:
                return qs.filter(section=section)
            return qs

        skipped_dropouts = 0

        # A promoted student must move into a section of the NEW year level
        # that teaches the same strand (SHS) or the same course (Bundled).
        # Leaving them in the old section leaves the roster saying
        # "Grade 12" inside a Grade 11 class - and the section decides where
        # the student belongs, so it has to follow.
        section_counts = {}

        def student_count(name):
            if name not in section_counts:
                section_counts[name] = Student.objects.filter(section=name).count()
            return section_counts[name]

        def target_section(student, level_type, grade_year):
            """The section of the new year level for this student's strand or
            course, or None when the school has not created one yet.

            The strand normally lives on the SECTION, not on the student
            row - the section is the authority - so the current section is
            consulted when the student carries no strand of their own.
            """
            current = Section.objects.filter(name=(student.section or "").strip()).first()
            strand_id = student.strand_id or (current.strand_id if current else None)
            course_id = student.course_fk_id or (current.course_id if current else None)

            queryset = Section.objects.filter(
                level_type=level_type, grade_year=grade_year
            )
            if level_type == "BUN" and course_id:
                # A bundled student is identified by the course.
                queryset = queryset.filter(course_id=course_id)
            elif strand_id:
                queryset = queryset.filter(strand_id=strand_id)
            elif course_id:
                queryset = queryset.filter(course_id=course_id)
            else:
                return None
            candidates = list(queryset.order_by("name"))
            if not candidates:
                return None
            # Keep the classes even: the section with the fewest students
            # takes the next one. The name breaks a tie, so the result is
            # the same every time.
            return min(candidates, key=lambda s: (student_count(s.name), s.name)).name

        unplaced = []

        # Dropout/inactive exclusion, counted on the unscoped-by-status query
        # so the UI can explain a no-op ("2 skipped (dropout)") instead of
        # silently promoting nothing. Only a CONFIRMED dropout blocks; a
        # reinstated record is history and the student is promotable again.
        excluded_q = (
            Q(dropout_record__status="confirmed")
            | Q(status__in=["Inactive", "Drop-out", "Transferred"])
        )

        def prepare(qs):
            """Count excluded, then return the promotable queryset."""
            nonlocal skipped_dropouts
            base = qs.filter(not_graduated)
            skipped_dropouts += base.filter(excluded_q).distinct().count()
            return base.filter(not_dropped_out, not_inactive)

        try:
            if promote_type in ["shs", "all"]:
                # Take the graduates FIRST. A student promoted from Grade 11
                # to Grade 12 in this run must not be graduated in the same
                # run - they would skip a whole year.
                grade_12_students = list(
                    prepare(
                        scoped(
                            Student.objects.filter(
                                Q(level_type="SHS", shs_grade="12")
                                | Q(current_grade_level="Grade 12"),
                            )
                        )
                    )
                )
                grade_11_students = list(
                    prepare(
                        scoped(
                            Student.objects.filter(
                                Q(level_type="SHS", shs_grade="11")
                                | Q(current_grade_level="Grade 11"),
                            )
                        )
                    )
                )

                for student in grade_11_students:
                    student.level_type = "SHS"
                    student.shs_grade = "12"
                    student.current_grade_level = "Grade 12"
                    student.enrollment_status = "Continuing"

                    target = target_section(student, "SHS", "Grade 12")
                    if target:
                        if student.section != target:
                            section_counts.pop(student.section, None)
                            student.section = target
                            section_counts[target] = section_counts.get(target, 0) + 1
                        # The section is the authority on the strand, so the
                        # student takes the new section's strand with them.
                        placed = Section.objects.filter(name=target).first()
                        if placed:
                            student.strand_id = placed.strand_id
                            student.course_fk_id = placed.course_id
                    else:
                        unplaced.append(
                            {
                                "name": f"{student.first_name} {student.last_name}",
                                "reason": "no Grade 12 section for this strand",
                                "section": student.section,
                            }
                        )

                    try:
                        # No fee table: carry the student's own fee forward and
                        # recompute the balance from actual payments.
                        if student.custom_tuition_fee:
                            student.tuition_balance = max(
                                Decimal("0"),
                                Decimal(str(student.custom_tuition_fee))
                                - sum(
                                    Decimal(str(p.amount or 0))
                                    for p in student.tuition_payments.all()
                                ),
                            )
                    except Exception as e:
                        logger.exception(
                            "Error updating tuition on promotion "
                            "student_id=%s exc=%s",
                            getattr(student, "id", None),
                            type(e).__name__,
                        )

                    student.save()
                    promoted_count += 1

                # The graduates were taken before the promotion above, so a
                # student who was just moved to Grade 12 is NOT among them.
                for student in grade_12_students:
                    student.level_type = "SHS"
                    student.shs_grade = "12"
                    student.enrollment_status = "Graduated"
                    student.current_grade_level = "Graduated"
                    student.status = "Graduated"
                    student.graduated_sy = _current_school_year() or None
                    student.save()
                    graduated_count += 1

            if promote_type in ["bundled", "all"]:
                # Same rule as the SHS branch: the graduates are taken first,
                # so a student moved from 1st to 2nd Year is not graduated in
                # the same run.
                year_2_students = list(
                    prepare(
                        scoped(
                            Student.objects.filter(
                                Q(level_type="BUN", college_year="2")
                                | Q(current_grade_level="2nd Year Bundled")
                                | Q(current_grade_level="2nd Year Tesda Accredited"),
                            )
                        )
                    )
                )
                year_1_students = list(
                    prepare(
                        scoped(
                            Student.objects.filter(
                                Q(level_type="BUN", college_year="1")
                                | Q(current_grade_level="1st Year Bundled")
                                | Q(current_grade_level="1st Year Tesda Accredited"),
                            )
                        )
                    )
                )

                for student in year_1_students:
                    student.level_type = "BUN"
                    student.college_year = "2"
                    student.current_grade_level = "2nd Year Bundled"
                    student.enrollment_status = "Continuing"

                    target = target_section(student, "BUN", "2nd Year")
                    if target:
                        if student.section != target:
                            section_counts.pop(student.section, None)
                            student.section = target
                            section_counts[target] = section_counts.get(target, 0) + 1
                        placed = Section.objects.filter(name=target).first()
                        if placed:
                            student.strand_id = placed.strand_id
                            student.course_fk_id = placed.course_id
                    else:
                        unplaced.append(
                            {
                                "name": f"{student.first_name} {student.last_name}",
                                "reason": "no 2nd Year section for this course",
                                "section": student.section,
                            }
                        )

                    try:
                        # No fee table: carry the student's own fee forward.
                        if student.custom_tuition_fee:
                            student.tuition_balance = max(
                                Decimal("0"),
                                Decimal(str(student.custom_tuition_fee))
                                - sum(
                                    Decimal(str(p.amount or 0))
                                    for p in student.tuition_payments.all()
                                ),
                            )
                    except Exception as e:
                        logger.exception(
                            "Error updating tuition on bundled promotion "
                            "student_id=%s exc=%s",
                            getattr(student, "id", None),
                            type(e).__name__,
                        )

                    student.save()
                    promoted_count += 1

                # The graduates were taken before the promotion above.
                for student in year_2_students:
                    student.level_type = "BUN"
                    student.college_year = "2"
                    student.enrollment_status = "Graduated"
                    student.current_grade_level = "Graduated"
                    student.status = "Graduated"
                    student.graduated_sy = _current_school_year() or None
                    student.save()
                    graduated_count += 1

            return Response(
                {
                    "success": True,
                    "message": f"Successfully promoted {promoted_count} students and graduated {graduated_count} students",
                    "promoted_count": promoted_count,
                    "graduated_count": graduated_count,
                    # Surfaced so the UI can explain a no-op instead of
                    # silently promoting nothing.
                    "skipped_dropouts": skipped_dropouts,
                    "section": section or None,
                    # Students who were promoted but could not be placed in a
                    # section of the new year level - the school has to
                    # create that section first.
                    "unplaced": unplaced,
                }
            )

        except Exception as e:
            return Response(
                {"success": False, "error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @staticmethod
    def _upload_file(request):
        """The uploaded spreadsheet, or a Response explaining why it is bad."""
        file = request.FILES.get("file")
        if not file:
            return None, Response(
                {"success": False, "error": "No file provided"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        name = (file.name or "").lower()
        if not name.endswith((".xlsx", ".xls", ".csv")):
            return None, Response(
                {"success": False,
                 "error": "Please upload an .xlsx, .xls or .csv file."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return file, None

    @staticmethod
    def _progress_entry(request, total):
        """Register a live progress counter for the loading screen."""
        progress_id = str(request.data.get("progress_id") or "").strip()
        entry = None
        if progress_id:
            while len(_BULK_IMPORT_PROGRESS) >= 40:
                _BULK_IMPORT_PROGRESS.pop(next(iter(_BULK_IMPORT_PROGRESS)), None)
            entry = {
                "total": total, "done": 0, "finished": False, "summary": None,
            }
            _BULK_IMPORT_PROGRESS[progress_id] = entry
        return progress_id, entry

    @staticmethod
    def _import_campus(request):
        """Every import needs an explicit campus the caller may use."""
        value = request.data.get("campus")
        if value in (None, ""):
            return None, Response(
                {"success": False, "error": "campus is required for import."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        campus = find_campus(value)
        if campus is None:
            return None, Response(
                {"success": False, "error": "Unknown campus."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if campus.pk not in allowed_campus_ids(request.user):
            return None, Response(
                {"success": False,
                 "error": "You are not allowed to import into campus %s." % campus.name},
                status=status.HTTP_403_FORBIDDEN,
            )
        return campus, None

    @action(detail=False, methods=["post"], url_path="bulk_upload/preview")
    def preview_upload(self, request):
        """Parse a spreadsheet and return what was understood. Writes nothing."""
        file, error = self._upload_file(request)
        if error:
            return error
        campus, error = self._import_campus(request)
        if error:
            return error
        try:
            sheets = read_sheets(file.read(), file.name)
            if not sheets or not any(sheet.get("rows") for sheet in sheets):
                return Response(
                    {"success": False, "error": "The file is empty."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            preview = build_preview(sheets, file.name, campus=campus)
            preview["success"] = True
            preview["message"] = "Review the students below before importing."
            return Response(preview)
        except Exception as exc:
            return Response(
                {"success": False, "error": str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["post"], url_path="bulk_upload/commit")
    def commit_upload(self, request):
        """Apply the rows the operator reviewed and edited on the confirm screen."""
        records = request.data.get("records")
        if not isinstance(records, list) or not records:
            return Response(
                {"success": False, "error": "No reviewed students to import."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(records) > 5000:
            return Response(
                {"success": False, "error": "Too many students in one import."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        cleaned = []
        for record in records:
            if not isinstance(record, dict):
                continue
            values = record.get("values") or {}
            if not isinstance(values, dict):
                values = {}
            cleaned.append({
                "sheet": str(record.get("sheet") or ""),
                "row": record.get("row", 0),
                "values": {k: ("" if values.get(k) is None else str(values.get(k)))
                           for k in RECORD_FIELDS},
            })
        _, entry = self._progress_entry(request, len(cleaned))
        try:
            summary = commit_records(
                cleaned, progress=entry,
                campus_ids=allowed_campus_ids(request.user),
            )
            if entry is not None:
                entry["finished"] = True
                entry["summary"] = {
                    "created": summary.get("created_count", 0),
                    "updated": summary.get("updated_count", 0),
                    "skipped": summary.get("skipped_count", 0),
                    "errors": len(summary.get("errors", [])),
                }
            return Response(summary)
        except Exception as exc:
            return Response(
                {"success": False, "error": str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["post"])
    def bulk_upload(self, request):
        """Fast path (scripts): parse and import without the review screen."""
        file, error = self._upload_file(request)
        if error:
            return error
        campus, error = self._import_campus(request)
        if error:
            return error
        try:
            sheets = read_sheets(file.read(), file.name)
            if not sheets or not any(sheet.get("rows") for sheet in sheets):
                return Response(
                    {"success": False, "error": "The file is empty."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            sheet = sheets[0]
            preview = extract_records(sheet, file.name, campus=campus)
            records = preview["records"]
            _, entry = self._progress_entry(request, len(records))
            summary = commit_records(
                records, progress=entry,
                campus_ids=allowed_campus_ids(request.user),
            )
            if entry is not None:
                entry["finished"] = True
                entry["summary"] = {
                    "created": summary.get("created_count", 0),
                    "updated": summary.get("updated_count", 0),
                    "skipped": summary.get("skipped_count", 0),
                    "errors": len(summary.get("errors", [])),
                }
            summary.update({
                "headers_found": [str(h) for h in
                                  (sheet.get("rows") or [[]])[0]
                                  if h not in (None, "")],
                "detected_columns": preview.get("detected_columns", {}),
                "sections_named_in_file": _sections_named_in_file(file.name or ""),
                "sections_updated": summary.get("sections_updated", 0),
                "rows_placed_by_file": 0,
                "rows_placed_by_strand_sample": [],
                "rows_with_placeholder_lrn": summary.get("rows_with_placeholder_lrn", 0),
            })
            return Response(summary)
        except Exception as exc:
            return Response(
                {"success": False, "error": str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], url_path="bulk_upload/progress")
    def import_progress(self, request):
        """Live progress of a running bulk import.

        The importing POST registers itself under a progress id the client
        generated and updates it per row; this endpoint is polled while that
        request is still running so the loading screen can count the students.
        """
        progress_id = str(request.query_params.get("id") or "").strip()
        entry = _BULK_IMPORT_PROGRESS.get(progress_id)
        if entry is None:
            return Response({"total": 0, "done": 0, "finished": False})
        return Response(
            {
                "total": entry.get("total", 0),
                "done": entry.get("done", 0),
                "finished": entry.get("finished", False),
                "summary": entry.get("summary"),
            }
        )

    @action(detail=False, methods=["get"])
    def by_section(self, request):
        """Get students by section"""
        section = request.query_params.get("section")
        if not section:
            return Response(
                {"error": "section parameter is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        students = Student.objects.filter(section=section).order_by(
            "last_name", "first_name"
        )
        serializer = self.get_serializer(students, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def by_grade(self, request):
        """Get students by grade level (supports SHS grades and college years)"""
        grade = request.query_params.get("grade")
        level_type = request.query_params.get("level_type")

        if not grade:
            return Response(
                {"error": "grade parameter is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        queryset = Student.objects.all()

        if level_type == "SHS":
            queryset = queryset.filter(level_type="SHS", shs_grade=grade)
        elif level_type == "BUN":
            queryset = queryset.filter(level_type="BUN", college_year=grade)
        elif level_type == "COL":
            queryset = queryset.filter(level_type="COL", college_year=grade)
        else:
            # Try to match either field if level_type not specified
            queryset = queryset.filter(Q(shs_grade=grade) | Q(college_year=grade))

        students = queryset.order_by("last_name", "first_name")
        serializer = self.get_serializer(students, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["post"])
    def test_upload(self, request):
        """Test endpoint to debug Excel uploads Ã¢â‚¬â€ DEBUG only."""
        if not settings.DEBUG:
            return Response(
                {"error": "Not available"},
                status=status.HTTP_403_FORBIDDEN,
            )

        file = request.FILES.get("file")
        if not file:
            return Response(
                {"error": "No file provided"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            workbook = load_workbook(io.BytesIO(file.read()))

            # Get sheet info
            sheet_names = workbook.sheetnames
            if "Student Data Enrollment" in sheet_names:
                sheet = workbook["Student Data Enrollment"]
            else:
                sheet = workbook.active

            # Get headers
            headers = []
            for cell in sheet[1]:
                if cell.value:
                    headers.append(str(cell.value).strip().lower())

            # Get first data row
            first_row = list(sheet.iter_rows(min_row=2, max_row=2, values_only=True))[0]

            return Response(
                {
                    "sheet_names": sheet_names,
                    "active_sheet": sheet.title,
                    "headers": headers,
                    "first_row_data": first_row,
                    "total_rows": sheet.max_row,
                }
            )
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

class StudentDocumentViewSet(SuperUserDeleteMixin, viewsets.ModelViewSet):
    """Document management"""

    queryset = StudentDocument.objects.all()
    serializer_class = StudentDocumentSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        """Verify a document"""
        document = self.get_object()
        document.is_verified = True
        document.verified_by = request.user
        document.verified_at = datetime.now()
        document.save()
        return Response(
            {"status": "verified", "message": "Document verified successfully"},
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"])
    def unverify(self, request, pk=None):
        """Unverify a document"""
        document = self.get_object()
        document.is_verified = False
        document.verified_by = None
        document.verified_at = None
        document.save()
        return Response(
            {"status": "unverified", "message": "Document unverified successfully"},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["get"])
    def pending(self, request):
        """Get all unverified documents"""
        documents = StudentDocument.objects.filter(is_verified=False)
        serializer = StudentDocumentSerializer(documents, many=True)
        return Response(serializer.data)

