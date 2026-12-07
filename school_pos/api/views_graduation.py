from .views_base import *  # noqa: F401,F403

class GraduationEventViewSet(CampusScopedMixin, viewsets.ModelViewSet):
    """Graduation event management"""

    queryset = GraduationEvent.objects.all().order_by("-event_date")
    serializer_class = GraduationEventSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=True, methods=["post"])
    def update_status(self, request, pk=None):
        """Update event status manually"""
        event = self.get_object()
        new_status = request.data.get("status")

        if not new_status or new_status not in dict(GraduationEvent.STATUS_CHOICES):
            return Response(
                {"error": "Invalid status"}, status=status.HTTP_400_BAD_REQUEST
            )

        event.status = new_status
        event.save()
        return Response({"status": "updated", "new_status": event.status})

    @action(detail=False, methods=["post"])
    def check_statuses(self, request):
        """Update all event statuses based on dates"""
        from django.utils import timezone

        today = timezone.now().date()
        updated_count = 0

        events = GraduationEvent.objects.exclude(status__in=["Completed", "Cancelled"])

        for event in events:
            original_status = event.status
            new_status = original_status

            # Registration -> Closed (deadline passed)
            if event.status == "Registration" and today > event.registration_deadline:
                new_status = "Closed"

            # Any -> Completed (event date passed)
            # Usually event day passing means it's done regardless of registration
            if today > event.event_date and new_status != "Cancelled":
                new_status = "Completed"

            if new_status != original_status:
                event.status = new_status
                event.save()
                updated_count += 1

        return Response(
            {
                "updated_count": updated_count,
                "message": f"Updated status for {updated_count} events",
            }
        )

    def get_queryset(self):
        """Search and filter events"""
        queryset = GraduationEvent.objects.all()
        search = self.request.query_params.get("search", "")
        status = self.request.query_params.get("status", "")

        if search:
            queryset = queryset.filter(
                Q(name__icontains=search) | Q(venue__icontains=search)
            )

        if status:
            queryset = queryset.filter(status=status)

        return scope_queryset(queryset.order_by("-event_date"), self.request.user)

    @action(detail=True, methods=["get"])
    def statistics(self, request, pk=None):
        """Get event statistics"""
        event = self.get_object()
        return Response(
            {
                "total_participants": event.get_total_participants(),
                "total_paid": float(event.get_total_paid()),
                "total_balance": float(event.get_total_balance()),
                "total_expected_revenue": float(event.get_total_expected_revenue()),
                "is_registration_open": event.is_registration_open(),
            }
        )

class StudentGraduationViewSet(CampusScopedMixin, viewsets.ModelViewSet):
    """Student graduation management"""

    queryset = StudentGraduation.objects.all().order_by("-registration_date")
    serializer_class = StudentGraduationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        """Search and filter student graduations"""
        queryset = StudentGraduation.objects.select_related(
            "student", "graduation_event"
        )

        search = self.request.query_params.get("search", "")
        status = self.request.query_params.get("status", "")
        level = self.request.query_params.get("level", "")
        event_id = self.request.query_params.get("event", "")

        if search:
            queryset = queryset.filter(
                Q(student__first_name__icontains=search)
                | Q(student__last_name__icontains=search)
                | Q(student__lrn__icontains=search)
            )

        if status:
            queryset = queryset.filter(status=status)

        if level:
            queryset = queryset.filter(graduation_level=level)

        if event_id:
            queryset = queryset.filter(graduation_event_id=event_id)

        return scope_queryset(queryset.order_by("-registration_date"), self.request.user)

    @action(detail=False, methods=["post"])
    def bulk_enroll(self, request):
        """Bulk enroll students from a section"""
        graduation_event_id = request.data.get("graduation_event_id")
        graduation_level = request.data.get("graduation_level")
        section = request.data.get("section")
        student_ids = request.data.get("student_ids", [])

        # Validate required fields
        if not graduation_event_id:
            return Response(
                {"error": "graduation_event_id is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not graduation_level:
            return Response(
                {"error": "graduation_level is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not section:
            return Response(
                {"error": "section is required"}, status=status.HTTP_400_BAD_REQUEST
            )
        if not student_ids or len(student_ids) == 0:
            return Response(
                {"error": "student_ids is required (no students found to enroll)"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            event = GraduationEvent.objects.get(id=graduation_event_id)
        except GraduationEvent.DoesNotExist:
            return Response(
                {"error": "Graduation event not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Check registration status - allow Planning or Registration status
        if event.status not in ["Planning", "Registration"]:
            return Response(
                {
                    "error": f"Registration is closed for this event (status: {event.status})"
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Check if deadline has passed (only if status is Registration)
        if event.status == "Registration" and not event.is_registration_open():
            return Response(
                {"error": "Registration deadline has passed for this event"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Check capacity
        if (
            event.max_participants > 0
            and event.get_total_participants() + len(student_ids)
            > event.max_participants
        ):
            return Response(
                {"error": "This would exceed the maximum participants limit"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        success_count = 0
        errors = []

        for student_id in student_ids:
            try:
                student = Student.objects.get(id=student_id)

                # Skip if already enrolled
                if StudentGraduation.objects.filter(
                    graduation_event=event, student=student
                ).exists():
                    errors.append(
                        f"{student.first_name} {student.last_name} is already registered"
                    )
                    continue

                # Create enrollment
                StudentGraduation.objects.create(
                    graduation_event=event,
                    student=student,
                    graduation_level=graduation_level,
                    section=section,
                    total_fee=event.total_fee_per_student,
                )
                success_count += 1

            except Student.DoesNotExist:
                errors.append(f"Student with ID {student_id} not found")

        return Response(
            {
                "success": True,
                "message": f"Successfully enrolled {success_count} students",
                "errors": errors,
            }
        )

class GraduationPaymentViewSet(CampusScopedMixin, SuperUserDeleteMixin, viewsets.ModelViewSet):
    """Graduation payment management"""

    queryset = GraduationPayment.objects.all().order_by("-payment_date")
    serializer_class = GraduationPaymentSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        """Create a graduation payment"""
        from django.db import transaction

        student_graduation_id = request.data.get("student_graduation_id")
        amount = request.data.get("amount")
        method = request.data.get("method", "Cash")
        reference_number = request.data.get("reference_number", "")
        gcash_number = request.data.get("gcash_number", "")
        remarks = request.data.get("remarks", "")

        if not student_graduation_id or not amount:
            return Response(
                {"error": "student_graduation_id and amount are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            amount = Decimal(str(amount))
        except (InvalidOperation, TypeError, ValueError) as exc:
            logger.warning("[graduation] invalid amount %r from user=%s: %s",
                           amount, request.user, exc)
            return Response(
                {"error": "Invalid amount"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            student_graduation = StudentGraduation.objects.get(id=student_graduation_id)
            campus = enforce_payment_campus(request, student_graduation.student, request.data)
        except StudentGraduation.DoesNotExist:
            return Response(
                {"error": "Student graduation record not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        if amount <= 0:
            return Response(
                {"error": "Amount must be greater than zero"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if amount > student_graduation.balance:
            return Response(
                {
                    "error": f"Amount cannot exceed balance of Ã¢â€šÂ±{student_graduation.balance}"
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            payment = GraduationPayment.objects.create(
                campus=campus,
                student_graduation=student_graduation,
                graduation_event=student_graduation.graduation_event,
                student=student_graduation.student,
                amount=amount,
                method=method,
                reference_number=reference_number,
                gcash_number=gcash_number,
                remarks=remarks,
                received_by=request.user.username,
                created_by=request.user,
            )

            # Refresh student_graduation to get updated balance and status
            student_graduation.refresh_from_db()

        # Include updated enrollment data in response so frontend can sync status
        payment_serializer = GraduationPaymentSerializer(payment)
        enrollment_serializer = StudentGraduationSerializer(student_graduation)

        return Response(
            {
                "payment": payment_serializer.data,
                "enrollment": enrollment_serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["get"])
    def by_student(self, request):
        """Get all payments for a specific student"""
        student_id = request.query_params.get("student_id")

        if not student_id:
            return Response(
                {"error": "student_id parameter required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payments = GraduationPayment.objects.filter(student_id=student_id).order_by(
            "-payment_date"
        )
        serializer = GraduationPaymentSerializer(payments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def statistics(self, request):
        """Get graduation payment statistics"""
        total_payments = GraduationPayment.objects.count()
        total_collected = (
            GraduationPayment.objects.aggregate(Sum("amount"))["amount__sum"] or 0
        )

        return Response(
            {
                "total_payments": total_payments,
                "total_collected": float(total_collected),
            }
        )

