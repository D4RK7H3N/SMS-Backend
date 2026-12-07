from .views_base import *  # noqa: F401,F403

class EducationalTourViewSet(CampusScopedMixin, viewsets.ModelViewSet):
    """Educational tour management"""

    queryset = EducationalTour.objects.all().order_by("-tour_date")
    serializer_class = EducationalTourSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["get"])
    def upcoming(self, request):
        """Get upcoming tours"""
        from django.utils import timezone

        tours = EducationalTour.objects.filter(
            tour_date__gte=timezone.now().date(), status__in=["Planned", "Ongoing"]
        )
        serializer = EducationalTourSerializer(tours, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["get"])
    def enrollments(self, request, pk=None):
        """Get enrollments for a tour"""
        tour = self.get_object()
        enrollments = tour.enrollments.all()
        serializer = TourEnrollmentSerializer(enrollments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def statistics(self, request):
        """Get tour statistics"""
        total_tours = EducationalTour.objects.count()
        active_tours = EducationalTour.objects.filter(
            status__in=["Planned", "Ongoing"]
        ).count()
        total_enrollments = TourEnrollment.objects.count()
        total_collected = (
            TourPayment.objects.aggregate(Sum("amount"))["amount__sum"] or 0
        )

        return Response(
            {
                "total_tours": total_tours,
                "active_tours": active_tours,
                "total_enrollments": total_enrollments,
                "total_collected": float(total_collected),
            }
        )

class TourEnrollmentViewSet(CampusScopedMixin, viewsets.ModelViewSet):
    """Tour enrollment management"""

    queryset = TourEnrollment.objects.all().order_by("-enrollment_date")
    serializer_class = TourEnrollmentSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        """Enroll a student in a tour"""
        tour_id = request.data.get("tour_id") or request.data.get("tour")
        student_id = request.data.get("student_id") or request.data.get("student")

        if not tour_id or not student_id:
            return Response(
                {"error": "tour_id and student_id are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            tour = EducationalTour.objects.get(id=tour_id)
            student = Student.objects.get(id=student_id)
        except (EducationalTour.DoesNotExist, Student.DoesNotExist):
            return Response(
                {"error": "Tour or Student not found"}, status=status.HTTP_404_NOT_FOUND
            )

        # Check if already enrolled
        existing_enrollment = TourEnrollment.objects.filter(
            tour=tour, student=student
        ).first()
        if existing_enrollment:
            return Response(
                {
                    "error": f"Student {student.first_name} {student.last_name} is already enrolled in this tour.",
                    "existing_enrollment": {
                        "id": existing_enrollment.id,
                        "status": existing_enrollment.status,
                        "enrollment_date": existing_enrollment.enrollment_date.isoformat(),
                        "total_fee": float(existing_enrollment.total_fee),
                        "amount_paid": float(existing_enrollment.amount_paid),
                        "balance": float(existing_enrollment.balance),
                    },
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Check slots
        if not tour.has_slots_available():
            return Response(
                {"error": "No slots available for this tour"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        total_fee = request.data.get("total_fee", tour.total_cost)

        enrollment = TourEnrollment.objects.create(
            tour=tour,
            student=student,
            total_fee=total_fee,
            balance=total_fee,
            parent_consent=request.data.get("parent_consent", False),
            medical_clearance=request.data.get("medical_clearance", False),
            notes=request.data.get("notes", ""),
        )

        serializer = TourEnrollmentSerializer(enrollment)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"])
    def by_student(self, request):
        """Get enrollments by student"""
        student_id = request.query_params.get("student_id")
        if not student_id:
            return Response(
                {"error": "student_id required"}, status=status.HTTP_400_BAD_REQUEST
            )

        enrollments = TourEnrollment.objects.filter(student_id=student_id)
        serializer = TourEnrollmentSerializer(enrollments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def by_tour(self, request):
        """Get enrollments by tour"""
        tour_id = request.query_params.get("tour_id")
        if not tour_id:
            return Response(
                {"error": "tour_id required"}, status=status.HTTP_400_BAD_REQUEST
            )

        enrollments = TourEnrollment.objects.filter(tour_id=tour_id)
        serializer = TourEnrollmentSerializer(enrollments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def pending(self, request):
        """Get all pending tour enrollments (with outstanding balance)"""
        enrollments = TourEnrollment.objects.filter(
            status__in=["Enrolled", "Partial"], balance__gt=0
        ).order_by("-enrollment_date")
        serializer = TourEnrollmentSerializer(enrollments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["post"])
    def bulk_enroll(self, request):
        """Bulk enroll students in a tour from a section"""
        tour_id = request.data.get("tour_id")
        section = request.data.get("section")
        student_ids = request.data.get("student_ids", [])

        if not all([tour_id, student_ids]):
            return Response(
                {"error": "tour_id and student_ids are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            tour = EducationalTour.objects.get(id=tour_id)
        except EducationalTour.DoesNotExist:
            return Response(
                {"error": "Tour not found"}, status=status.HTTP_404_NOT_FOUND
            )

        # Check slots availability
        available_slots = (
            tour.max_participants - tour.get_total_participants()
            if tour.max_participants > 0
            else len(student_ids)
        )
        if len(student_ids) > available_slots:
            return Response(
                {
                    "error": f"Not enough slots available. Only {available_slots} slots remaining."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        success_count = 0
        errors = []

        for student_id in student_ids:
            try:
                student = Student.objects.get(id=student_id)

                # Skip if already enrolled
                if TourEnrollment.objects.filter(tour=tour, student=student).exists():
                    errors.append(
                        f"{student.first_name} {student.last_name} is already enrolled"
                    )
                    continue

                # Create enrollment
                TourEnrollment.objects.create(
                    tour=tour,
                    student=student,
                    total_fee=tour.total_cost,
                    balance=tour.total_cost,
                    parent_consent=False,
                    medical_clearance=False,
                    notes=f"Bulk enrolled from section {section}"
                    if section
                    else "Bulk enrolled",
                )
                success_count += 1

            except Student.DoesNotExist:
                errors.append(f"Student with ID {student_id} not found")

        return Response(
            {
                "success": True,
                "message": f"Successfully enrolled {success_count} students",
                "enrolled_count": success_count,
                "errors": errors,
            }
        )

class TourPaymentViewSet(CampusScopedMixin, SuperUserDeleteMixin, viewsets.ModelViewSet):
    """Tour payment management"""

    queryset = TourPayment.objects.all().order_by("-payment_date")
    serializer_class = TourPaymentSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        """Create tour payment"""
        # Accept both spellings callers have used; ToursPage sends
        # tour_enrollment, older payloads enrollment_id.
        enrollment_id = request.data.get("enrollment_id") or request.data.get(
            "tour_enrollment"
        )
        amount = request.data.get("amount")

        if not enrollment_id or not amount:
            return Response(
                {"error": "enrollment_id and amount are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            enrollment = TourEnrollment.objects.get(id=enrollment_id)
            amount = Decimal(str(amount))

            # Prevent payments that exceed the remaining balance
            if amount > enrollment.balance:
                return Response(
                    {
                        "error": f"Payment amount (Ã¢â€šÂ±{amount:.2f}) exceeds remaining balance (Ã¢â€šÂ±{enrollment.balance:.2f})"
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Prevent negative or zero payments
            if amount <= 0:
                return Response(
                    {"error": "Payment amount must be greater than 0"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        except TourEnrollment.DoesNotExist:
            return Response(
                {"error": "Enrollment not found"}, status=status.HTTP_404_NOT_FOUND
            )
        except (InvalidOperation, TypeError, ValueError) as exc:
            logger.warning("[tour] invalid amount %r from user=%s: %s",
                           amount, request.user, exc)
            return Response(
                {"error": "Invalid amount"}, status=status.HTTP_400_BAD_REQUEST
            )

        payment = TourPayment.objects.create(
            campus=enforce_payment_campus(request, enrollment.student, request.data),
            enrollment=enrollment,
            tour=enrollment.tour,
            student=enrollment.student,
            amount=amount,
            # Callers send payment_method (the shared payment modal); the
            # legacy field name here is method.
            method=request.data.get("method") or request.data.get("payment_method", "Cash"),
            reference_number=request.data.get("reference_number", ""),
            received_by=request.data.get("received_by", request.user.username),
            remarks=request.data.get("remarks", ""),
            created_by=request.user,
        )

        serializer = TourPaymentSerializer(payment)
        return Response(
            {
                **serializer.data,
                "previous_balance": float(enrollment.balance + amount),
                "remaining_balance": float(enrollment.balance),
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["get"])
    def by_student(self, request):
        """Get payments by student"""
        student_id = request.query_params.get("student_id")
        if not student_id:
            return Response(
                {"error": "student_id required"}, status=status.HTTP_400_BAD_REQUEST
            )

        payments = TourPayment.objects.filter(student_id=student_id)
        serializer = TourPaymentSerializer(payments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def by_tour(self, request):
        """Get payments by tour"""
        tour_id = request.query_params.get("tour_id")
        if not tour_id:
            return Response(
                {"error": "tour_id required"}, status=status.HTTP_400_BAD_REQUEST
            )

        payments = TourPayment.objects.filter(tour_id=tour_id)
        serializer = TourPaymentSerializer(payments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def statistics(self, request):
        """Get tour payment statistics"""
        from django.db.models import Sum, Count
        from django.db.models.functions import TruncDate, TruncMonth

        # Date filtering
        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")

        queryset = TourPayment.objects.all()

        if date_from:
            queryset = queryset.filter(payment_date__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(payment_date__date__lte=date_to)

        # Total statistics
        totals = queryset.aggregate(total_amount=Sum("amount"), total_count=Count("id"))

        # Daily breakdown
        daily = (
            queryset.annotate(date=TruncDate("payment_date"))
            .values("date")
            .annotate(amount=Sum("amount"), count=Count("id"))
            .order_by("-date")
        )

        # Monthly breakdown
        monthly = (
            queryset.annotate(month=TruncMonth("payment_date"))
            .values("month")
            .annotate(amount=Sum("amount"), count=Count("id"))
            .order_by("-month")
        )

        # By payment method
        by_method = (
            queryset.values("method")
            .annotate(amount=Sum("amount"), count=Count("id"))
            .order_by("-amount")
        )

        # By tour
        by_tour = (
            queryset.values("tour__name")
            .annotate(amount=Sum("amount"), count=Count("id"))
            .order_by("-amount")
        )

        return Response(
            {
                "totals": {
                    "total_amount": float(totals["total_amount"] or 0),
                    "total_count": totals["total_count"] or 0,
                },
                "daily": [
                    {
                        "date": item["date"].isoformat() if item["date"] else None,
                        "amount": float(item["amount"] or 0),
                        "count": item["count"],
                    }
                    for item in daily
                ],
                "monthly": [
                    {
                        "month": item["month"].strftime("%Y-%m")
                        if item["month"]
                        else None,
                        "amount": float(item["amount"] or 0),
                        "count": item["count"],
                    }
                    for item in monthly
                ],
                "by_method": [
                    {
                        "method": item["method"],
                        "amount": float(item["amount"] or 0),
                        "count": item["count"],
                    }
                    for item in by_method
                ],
                "by_tour": [
                    {
                        "tour": item["tour__name"],
                        "amount": float(item["amount"] or 0),
                        "count": item["count"],
                    }
                    for item in by_tour
                ],
            }
        )

