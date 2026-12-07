from .views_base import *  # noqa: F401,F403

class AssessmentTypeViewSet(viewsets.ModelViewSet):
    """Assessment type management"""

    queryset = AssessmentType.objects.all()
    serializer_class = AssessmentTypeSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        """Filter to active by default for list, but allow all for detail/update/delete"""
        if self.action == "list":
            return AssessmentType.objects.filter(is_active=True)
        return AssessmentType.objects.all()

    @action(detail=False, methods=["get"])
    def by_level(self, request):
        """Get assessment types by level"""
        level = request.query_params.get("level", "ALL")
        types = AssessmentType.objects.filter(
            Q(applicable_to=level) | Q(applicable_to="ALL"), is_active=True
        )
        serializer = AssessmentTypeSerializer(types, many=True)
        return Response(serializer.data)

class StudentAssessmentViewSet(CampusScopedMixin, viewsets.ModelViewSet):
    """Student assessment management"""

    queryset = StudentAssessment.objects.all().order_by("-date_assessed")
    serializer_class = StudentAssessmentSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        """Create a student assessment"""
        student_id = request.data.get("student_id")
        assessment_type_id = request.data.get("assessment_type_id")

        if not student_id or not assessment_type_id:
            return Response(
                {"error": "student_id and assessment_type_id are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            student = Student.objects.get(id=student_id)
            assessment_type = AssessmentType.objects.get(id=assessment_type_id)
        except (Student.DoesNotExist, AssessmentType.DoesNotExist):
            return Response(
                {"error": "Student or Assessment Type not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Check if already exists
        existing_assessment = StudentAssessment.objects.filter(
            student=student, assessment_type=assessment_type
        ).first()
        if existing_assessment:
            return Response(
                {
                    "error": f"Student {student.first_name} {student.last_name} already has this assessment assigned.",
                    "existing_assessment": {
                        "id": existing_assessment.id,
                        "status": existing_assessment.status,
                        "date_assessed": existing_assessment.date_assessed.isoformat(),
                        "total_fee": float(existing_assessment.total_fee),
                        "amount_paid": float(existing_assessment.amount_paid),
                        "balance": float(existing_assessment.balance),
                    },
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        total_fee = request.data.get("total_fee", assessment_type.amount)

        assessment = StudentAssessment.objects.create(
            student=student,
            assessment_type=assessment_type,
            total_fee=total_fee,
            balance=total_fee,
            notes=request.data.get("notes", ""),
            assessed_by=request.data.get("assessed_by", request.user.username),
        )

        serializer = StudentAssessmentSerializer(assessment)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"])
    def by_student(self, request):
        """Get assessments by student"""
        student_id = request.query_params.get("student_id")
        if not student_id:
            return Response(
                {"error": "student_id required"}, status=status.HTTP_400_BAD_REQUEST
            )

        assessments = StudentAssessment.objects.filter(student_id=student_id)
        serializer = StudentAssessmentSerializer(assessments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def pending(self, request):
        """Get all pending assessments (with outstanding balance)"""
        assessments = StudentAssessment.objects.filter(
            status__in=["Pending", "Partial"], balance__gt=0
        ).order_by("-date_assessed")
        serializer = StudentAssessmentSerializer(assessments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["post"])
    def bulk_enroll(self, request):
        """Bulk assign assessments to students from a section"""
        assessment_type_id = request.data.get("assessment_type_id")
        section = request.data.get("section")
        student_ids = request.data.get("student_ids", [])

        if not all([assessment_type_id, student_ids]):
            return Response(
                {"error": "assessment_type_id and student_ids are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            assessment_type = AssessmentType.objects.get(id=assessment_type_id)
        except AssessmentType.DoesNotExist:
            return Response(
                {"error": "Assessment type not found"}, status=status.HTTP_404_NOT_FOUND
            )

        success_count = 0
        errors = []

        for student_id in student_ids:
            try:
                student = Student.objects.get(id=student_id)

                # Skip if already has this assessment
                if StudentAssessment.objects.filter(
                    student=student, assessment_type=assessment_type
                ).exists():
                    errors.append(
                        f"{student.first_name} {student.last_name} already has this assessment"
                    )
                    continue

                # Create assessment
                StudentAssessment.objects.create(
                    student=student,
                    assessment_type=assessment_type,
                    total_fee=assessment_type.amount,
                    balance=assessment_type.amount,
                    notes=f"Bulk assigned from section {section}"
                    if section
                    else "Bulk assigned",
                    assessed_by=request.user.username,
                )
                success_count += 1

            except Student.DoesNotExist:
                errors.append(f"Student with ID {student_id} not found")

        return Response(
            {
                "success": True,
                "message": f"Successfully assigned assessment to {success_count} students",
                "assigned_count": success_count,
                "errors": errors,
            }
        )

class AssessmentPaymentViewSet(CampusScopedMixin, SuperUserDeleteMixin, viewsets.ModelViewSet):
    """Assessment payment management"""

    queryset = AssessmentPayment.objects.all().order_by("-payment_date")
    serializer_class = AssessmentPaymentSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        """Create assessment payment"""
        # Accept both 'assessment_id' and 'assessment' from frontend
        assessment_id = request.data.get("assessment_id") or request.data.get(
            "assessment"
        )
        amount = request.data.get("amount")

        if not assessment_id or not amount:
            return Response(
                {"error": "assessment_id (or assessment) and amount are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            assessment = StudentAssessment.objects.get(id=assessment_id)
            amount = Decimal(str(amount))

            # Same guards the tour-payments endpoint applies: no zero or
            # negative collections, and never more than the outstanding
            # balance.
            if amount <= 0:
                return Response(
                    {"error": "Payment amount must be greater than 0"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if amount > assessment.balance:
                return Response(
                    {
                        "error": f"Payment amount (Ã¢â€šÂ±{amount:.2f}) exceeds remaining balance (Ã¢â€šÂ±{assessment.balance:.2f})"
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except StudentAssessment.DoesNotExist:
            return Response(
                {"error": "Assessment not found"}, status=status.HTTP_404_NOT_FOUND
            )
        except (InvalidOperation, TypeError, ValueError) as exc:
            logger.warning("[assessment] invalid amount %r from user=%s: %s",
                           amount, request.user, exc)
            return Response(
                {"error": "Invalid amount"}, status=status.HTTP_400_BAD_REQUEST
            )

        # Store previous balance before payment
        campus = enforce_payment_campus(request, assessment.student, request.data)
        previous_balance = float(assessment.balance)

        payment = AssessmentPayment.objects.create(
            campus=campus,
            assessment=assessment,
            student=assessment.student,
            assessment_type=assessment.assessment_type,
            amount=amount,
            payment_method=request.data.get("payment_method", "Cash"),
            reference_number=request.data.get("reference_number", ""),
            gcash_number=request.data.get("gcash_number", ""),
            received_by=request.data.get("received_by", request.user.username),
            remarks=request.data.get("remarks", ""),
            created_by=request.user,
        )

        # Refresh assessment from database to get updated balance and amount_paid
        assessment.refresh_from_db()

        serializer = AssessmentPaymentSerializer(payment)
        return Response(
            {
                **serializer.data,
                "previous_balance": previous_balance,
                "remaining_balance": float(assessment.balance),
                "total_paid": float(assessment.amount_paid),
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

        payments = AssessmentPayment.objects.filter(student_id=student_id)
        serializer = AssessmentPaymentSerializer(payments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def statistics(self, request):
        """Get assessment payment statistics"""
        from django.db.models import Sum, Count
        from django.db.models.functions import TruncDate, TruncMonth

        # Date filtering
        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")

        queryset = AssessmentPayment.objects.all()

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
            queryset.values("payment_method")
            .annotate(amount=Sum("amount"), count=Count("id"))
            .order_by("-amount")
        )

        # By assessment type
        by_type = (
            queryset.values("assessment_type__name")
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
                        "method": item["payment_method"],
                        "amount": float(item["amount"] or 0),
                        "count": item["count"],
                    }
                    for item in by_method
                ],
                "by_type": [
                    {
                        "type": item["assessment_type__name"],
                        "amount": float(item["amount"] or 0),
                        "count": item["count"],
                    }
                    for item in by_type
                ],
            }
        )

