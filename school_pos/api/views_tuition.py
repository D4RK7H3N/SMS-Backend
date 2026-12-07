from .views_base import *  # noqa: F401,F403

class TuitionPaymentViewSet(CampusScopedMixin, SuperUserDeleteMixin, viewsets.ModelViewSet):
    """Tuition payment management - handles payments and updates student balance"""

    serializer_class = TuitionPaymentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return scope_queryset(TuitionPayment.objects.all().select_related("student").order_by("-date"), self.request.user)

    def _ensure_unique_reference(self, payment):
        """The RCT reference is minted as max+1; two cashiers settling at the
        same moment can read the same max, so a collision is rewritten using
        the payment's own id - unique by construction."""
        if (
            payment.reference_number
            and TuitionPayment.objects.filter(
                reference_number=payment.reference_number
            )
            .exclude(id=payment.id)
            .exists()
        ):
            payment.reference_number = (
                f"RCT-{timezone.localdate().strftime('%Y%m%d')}-{payment.id}"
            )
            payment.save(update_fields=["reference_number"])

    def perform_destroy(self, instance):
        """Deleting a payment must bring the student's balance back in step
        with the rows that remain - the create path writes the balance, the
        delete path used to leave it stale."""
        from django.db import transaction
        from django.db.models import Sum as _Sum

        student = instance.student
        amount = instance.amount or Decimal("0")
        with transaction.atomic():
            instance.delete()
            remaining = (
                TuitionPayment.objects.filter(student=student)
                .aggregate(_s=_Sum("amount"))["_s"]
                or Decimal("0")
            )
            if student.custom_tuition_fee:
                student.tuition_balance = max(
                    Decimal("0"), student.custom_tuition_fee - remaining
                )
            else:
                # No fee on record - the balance was simply reduced by the
                # payment, so give the taken amount back.
                student.tuition_balance = max(
                    Decimal("0"), (student.tuition_balance or Decimal("0")) + amount
                )
            student.save(update_fields=["tuition_balance"])

    def _generate_reference_number(self):
        """Generate a unique reference number in format RCT-YYYYMMDD-####"""
        from django.db.models import Max as MaxFunc
        today_str = datetime.now().strftime("%Y%m%d")
        prefix = f"RCT-{today_str}-"
        last = TuitionPayment.objects.filter(
            reference_number__startswith=prefix
        ).aggregate(MaxFunc("reference_number"))["reference_number__max"]
        if last:
            seq = int(last.split("-")[-1]) + 1
        else:
            seq = 1
        return f"{prefix}{seq:04d}"

    @action(detail=False, methods=["get"], url_path="records")
    def records(self, request):
        """Return aggregated tuition records per student"""
        from django.db.models import Sum, Max as MaxDate, Count

        students_with_data = Student.objects.filter(
            Q(custom_tuition_fee__gt=0) | Q(tuition_payments__isnull=False)
        ).distinct()

        agg = TuitionPayment.objects.values("student_id").annotate(
            amount_paid=Sum("amount"),
            payment_count=Count("id"),
            latest_payment_date=MaxDate("payment_date"),
        )

        payment_agg = {a["student_id"]: a for a in agg}

        records = []
        for student in students_with_data:
            pa = payment_agg.get(student.id, {})
            total_tuition = float(student.custom_tuition_fee or 0)
            amount_paid = float(pa.get("amount_paid") or 0)
            if total_tuition == 0:
                total_tuition = float(student.tuition_balance or 0) + amount_paid
            balance = total_tuition - amount_paid
# Overpayment must not be silently discarded. balance stays clamped at 0 so
            # existing consumers (settle flow, status) keep working, but the
            # credit is reported separately instead of vanishing.
            overpayment = 0
            if balance < 0:
                overpayment = round(-balance, 2)
                balance = 0

            status = "unpaid"
            if total_tuition > 0 and amount_paid >= total_tuition:
                status = "paid"
            elif amount_paid > 0:
                status = "partial"

            records.append({
                "student_id": student.id,
                "student_name": f"{student.first_name} {student.last_name}",
                "lrn": getattr(student, "lrn", "") or "",
                # Grade: prefer explicit current_grade_level; fall back to shs_grade
                # / college_year so older students (set before promotion) still show
                "grade": (
                    getattr(student, "current_grade_level", "")
                    or ("Grade " + student.shs_grade if getattr(student, "level_type", "") == "SHS" and student.shs_grade else "")
                    or ({"1": "1st Year", "2": "2nd Year"}.get(student.college_year, "") if getattr(student, "level_type", "") in ("BUN", "COL") else "")
                ),
                "section": getattr(student, "section", "") or "",
                "total_tuition": total_tuition,
                "amount_paid": amount_paid,
                "balance": balance,
                "overpayment": overpayment,
                "status": status,
                "payment_count": pa.get("payment_count", 0),
                "latest_payment_date": pa.get("latest_payment_date"),
                "latest_payment_method": None,
                "school_year": getattr(student, "school_year", "") or "",
            })

        records.sort(key=lambda r: r["student_name"].lower())

        page = self.paginate_queryset(records)
        if page is not None:
            serializer = TuitionRecordSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = TuitionRecordSerializer(records, many=True)
        return Response(serializer.data)

    def create(self, request, *args, **kwargs):
        """Create a tuition payment and update student balance"""
        from django.db import transaction

        student_id = request.data.get("student_id")
        total_tuition = request.data.get("total_tuition")
        amount = request.data.get("amount")
        amount_paid = request.data.get("amount_paid")
        payment_method = request.data.get("payment_method", "Cash")
        payment_date = request.data.get("payment_date")
        description = request.data.get("description", "")
        notes = request.data.get("notes", "")
        gcash_number = request.data.get("gcash_number", "")
        gcash_reference = request.data.get("gcash_reference", "")
        check_number = request.data.get("check_number", "")
        check_bank = request.data.get("check_bank", "")
        school_year = request.data.get("school_year", "")

        if not student_id:
            return Response(
                {"error": "student_id is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            try:
                student = Student.objects.select_for_update().get(id=student_id)
                campus = enforce_payment_campus(request, student, request.data)
            except Student.DoesNotExist:
                return Response(
                    {"error": "Student not found"}, status=status.HTTP_404_NOT_FOUND
                )

            # Handle initial tuition setup (from enrollment) vs payment
            if total_tuition is not None:
                # Initial tuition setup mode Ã¢â‚¬â€ set student's balance to total_tuition minus amount_paid
                try:
                    total = Decimal(str(total_tuition))
                    paid = Decimal(str(amount_paid or 0))
                except (InvalidOperation, TypeError, ValueError) as exc:
                    logger.warning("[tuition] invalid setup figures total=%r paid=%r user=%s: %s",
                                   total_tuition, amount_paid, request.user, exc)
                    return Response(
                        {"error": "Invalid total_tuition or amount_paid"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                if paid > total:
                    return Response(
                        {"error": "Amount paid cannot exceed total tuition"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                # This branch serves two callers that mean different things by
                # `amount_paid`:
                #   * enrollment  - a brand-new fee, so `paid` IS this payment
                #   * settle/retop - an existing fee, and `paid` is the running
                #                    total to bring the account up to
                # Writing the cumulative figure straight into a new row
                # double-counted it: 8,500 already paid with 3,500 left,
                # settling "in full" added a row of 12,000 instead of 3,500,
                # so the account read 20,500 paid against a 12,000 fee and
                # showed a phantom 8,500 overpayment on the SOA.
                already_paid = TuitionPayment.objects.filter(
                    student=student
                ).aggregate(_s=Sum("amount"))["_s"] or Decimal("0")
                this_payment = (paid - already_paid) if already_paid > 0 else paid
                if this_payment < 0:
                    this_payment = Decimal("0")

                student.tuition_balance = total - paid
                student.custom_tuition_fee = total
                if school_year:
                    student.school_year = school_year
                student.save()

                # Create an initial payment record if amount_paid > 0
                if this_payment > 0:
                    method_map = {
                        "cash": "Cash", "gcash": "GCash", "check": "Bank Transfer",
                        "bank_transfer": "Bank Transfer", "card": "Credit/Debit Card",
                    }
                    method = method_map.get(payment_method.lower(), "Cash")
                    ref_number = self._generate_reference_number()
                    parsed_payment_date = None
                    if payment_date:
                        try:
                            parsed_payment_date = datetime.strptime(payment_date, "%Y-%m-%d").date()
                        except ValueError as exc:
                            logger.debug("[tuition] unparseable payment date %r: %s",
                                         payment_date, exc)
                    # The RCT reference is minted as max+1; two cashiers
                    # settling at the same moment can read the same max and
                    # the unique constraint rejects the second insert. Retry
                    # with a reference built from a random token instead of
                    # failing the payment on the school's busiest day.
                    payment_kwargs = dict(
                        student=student,
                        campus=campus,
                        amount=this_payment,
                        method=method,
                        reference_number=ref_number,
                        payment_date=parsed_payment_date,
                        payment_method=payment_method,
                        notes=notes or None,
                        remarks=description or "Initial payment upon enrollment",
                        terminal=resolve_terminal(request),
                        created_by=request.user if request.user.is_authenticated else None,
                    )
                    for attempt in range(3):
                        try:
                            payment = TuitionPayment.objects.create(**payment_kwargs)
                            self._ensure_unique_reference(payment)
                            break
                        except IntegrityError:
                            if attempt == 2:
                                raise
                            payment_kwargs["reference_number"] = (
                                f"RCT-{timezone.localdate().strftime('%Y%m%d')}-"
                                + uuid4().hex[:8].upper()
                            )
                else:
                    payment = None

                return Response(
                    {
                        "id": payment.id if payment else None,
                        "reference_number": payment.reference_number if payment else None,
                        "student_id": student.id,
                        "student_name": f"{student.first_name} {student.last_name}",
                        "lrn": student.lrn or "",
                        "grade": student.current_grade_level or "",
                        "total_tuition": float(total),
                        "amount_paid": float(paid),
                        "remaining_balance": float(student.tuition_balance),
                        "payment_date": payment_date,
                        "payment_method": payment_method,
                        "is_initial_setup": True,
                    },
                    status=status.HTTP_201_CREATED,
                )

            # Normal payment mode
            if not amount:
                return Response(
                    {"error": "amount is required"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                amount = Decimal(str(amount))
            except (InvalidOperation, TypeError, ValueError) as exc:
                logger.warning("[tuition] invalid amount %r from user=%s: %s",
                               amount, request.user, exc)
                return Response(
                    {"error": "Invalid amount"}, status=status.HTTP_400_BAD_REQUEST
                )

            # Store previous balance for receipt
            previous_balance = float(student.tuition_balance)

            # Map frontend payment method to model choices
            method_map = {
                "cash": "Cash",
                "gcash": "GCash",
                "check": "Bank Transfer",
                "bank_transfer": "Bank Transfer",
                "card": "Credit/Debit Card",
            }
            method = method_map.get(payment_method.lower(), "Cash")

            # Build reference number
            reference_no = ""
            if gcash_reference:
                reference_no = gcash_reference
            elif check_number:
                reference_no = (
                    f"{check_bank} - {check_number}" if check_bank else check_number
                )

            ref_number = self._generate_reference_number()
            parsed_payment_date = None
            if payment_date:
                try:
                    parsed_payment_date = datetime.strptime(payment_date, "%Y-%m-%d").date()
                except ValueError as exc:
                    logger.debug("[tuition] unparseable payment date %r: %s",
                                 payment_date, exc)

            payment_kwargs = dict(
                student=student,
                campus=campus,
                amount=amount,
                method=method,
                gcash_number=gcash_number or None,
                reference_no=reference_no or None,
                reference_number=ref_number,
                payment_date=parsed_payment_date,
                payment_method=payment_method,
                notes=notes or None,
                remarks=description or None,
                terminal=resolve_terminal(request),
                created_by=request.user if request.user.is_authenticated else None,
            )
            for attempt in range(3):
                try:
                    payment = TuitionPayment.objects.create(**payment_kwargs)
                    self._ensure_unique_reference(payment)
                    break
                except IntegrityError:
                    if attempt == 2:
                        raise
                    payment_kwargs["reference_number"] = (
                        f"RCT-{timezone.localdate().strftime('%Y%m%d')}-"
                        + uuid4().hex[:8].upper()
                    )

            # Update student's tuition balance (reduce by payment amount)
            student.tuition_balance = max(
                Decimal("0"), student.tuition_balance - amount
            )
            if school_year:
                student.school_year = school_year
            student.save()

            # Return response with payment details for receipt
            return Response(
                {
                    "id": payment.id,
                    "reference_number": payment.reference_number,
                    "student_id": student.id,
                    "student_name": f"{student.first_name} {student.last_name}",
                    "lrn": student.lrn or "",
                    "grade": student.current_grade_level or "",
                    "amount": float(amount),
                    "method": method,
                    "payment_method": payment_method,
                    "payment_date": payment_date,
                    "gcash_number": gcash_number,
                    "gcash_reference": gcash_reference,
                    "check_number": check_number,
                    "reference_no": reference_no,
                    "notes": notes,
                    "remarks": description,
                    "previous_balance": previous_balance,
                    "remaining_balance": float(student.tuition_balance),
                    "created_at": payment.created_at.isoformat(),
                    "date": payment.date.isoformat(),
                },
                status=status.HTTP_201_CREATED,
            )

    def update(self, request, *args, **kwargs):
        """Update a tuition record and keep the student's ledger consistent.

        The Students page edits a student's tuition as a pair: the fee for the
        school year and the running total PAID for that year. Writing that
        running total into the edited row inflated the year's total - a
        student with two payments of 3,000 showed 12,000 paid when 9,000 was
        entered - and the payment method was stored lower-cased.

        The edited row therefore carries only the part of the year's total
        that the other rows of that year do not already cover.
        """
        from decimal import Decimal
        from django.db import transaction

        partial = kwargs.pop("partial", False)
        instance = self.get_object()

        total_tuition = request.data.get("total_tuition")
        amount_paid = request.data.get("amount_paid")
        student_id = request.data.get("student_id") or instance.student_id
        school_year = request.data.get("school_year") or instance.school_year or ""

        if total_tuition is None and amount_paid is None:
            # A plain edit of the row's own fields. Partial, so a caller can
            # send just { amount } or { notes } without the full payload.
            serializer = self.get_serializer(instance, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            self.perform_update(serializer)
            return Response(serializer.data)

        try:
            total_d = Decimal(str(total_tuition)) if total_tuition is not None else None
            paid_d = Decimal(str(amount_paid)) if amount_paid is not None else None
        except (TypeError, ValueError, ArithmeticError):
            return Response(
                {"error": "Invalid total_tuition or amount_paid"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            student = (
                Student.objects.select_for_update().filter(id=student_id).first()
            )
            if student is None:
                return Response(
                    {"error": "Student not found"}, status=status.HTTP_404_NOT_FOUND
                )

            # The payments of that school year other than the edited one.
            others = TuitionPayment.objects.filter(
                student=student, school_year=school_year
            ).exclude(pk=instance.pk)
            other_paid = others.aggregate(_s=Sum("amount"))["_s"] or Decimal("0")

            if paid_d is not None:
                if paid_d < other_paid:
                    return Response(
                        {
                            "error": (
                                f"The other payments for {school_year or 'this school year'} "
                                f"already total {other_paid}."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                row_amount = paid_d - other_paid
            else:
                row_amount = Decimal(str(instance.amount))

            if row_amount == 0 and not others.exists():
                # Nothing is paid for that year any more - drop the row
                # instead of leaving a zero payment in the ledger.
                instance.delete()
            else:
                instance.amount = row_amount
                instance.school_year = school_year or instance.school_year
                method = request.data.get("payment_method")
                if method:
                    method_map = {
                        "cash": "Cash",
                        "gcash": "GCash",
                        "check": "Bank Transfer",
                        "bank_transfer": "Bank Transfer",
                        "card": "Credit/Debit Card",
                    }
                    instance.method = method_map.get(str(method).lower(), "Cash")
                payment_date = request.data.get("payment_date")
                if payment_date:
                    try:
                        instance.payment_date = datetime.strptime(
                            payment_date, "%Y-%m-%d"
                        ).date()
                    except ValueError:
                        pass
                if request.data.get("notes") is not None:
                    instance.notes = request.data.get("notes") or None
                instance.save()

            # The student's fee and balance for that school year. The balance
            # always follows what the year really holds: the other rows plus
            # the edited one.
            year_paid = other_paid + row_amount
            fee_d = (
                total_d
                if total_d is not None
                else (student.custom_tuition_fee or Decimal("0"))
            )
            if total_d is not None:
                student.custom_tuition_fee = total_d
            student.tuition_balance = max(Decimal("0"), fee_d - year_paid)
            if school_year:
                student.school_year = school_year
            student.save(
                update_fields=["custom_tuition_fee", "tuition_balance", "school_year"]
            )

        return Response(
            {
                "success": True,
                "student_id": student.id,
                "student_name": f"{student.first_name} {student.last_name}",
                "total_tuition": float(student.custom_tuition_fee or 0),
                "amount_paid": float(paid_d if paid_d is not None else 0),
                "remaining_balance": float(student.tuition_balance or 0),
                "school_year": school_year,
            }
        )

    def partial_update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    @action(detail=False, methods=["get"])
    def by_student(self, request):
        """Get all payments for a specific student"""
        student_id = request.query_params.get("student_id")

        if not student_id:
            return Response(
                {"error": "student_id parameter required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payments = TuitionPayment.objects.filter(student_id=student_id).order_by(
            "-date"
        )
        serializer = TuitionPaymentSerializer(payments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def statistics(self, request):
        """Get tuition payment statistics"""
        total_payments = TuitionPayment.objects.count()
        total_collected = (
            TuitionPayment.objects.aggregate(Sum("amount"))["amount__sum"] or 0
        )
        total_outstanding = (
            Student.objects.aggregate(Sum("tuition_balance"))["tuition_balance__sum"]
            or 0
        )

        return Response(
            {
                "total_payments": total_payments,
                "total_collected": float(total_collected),
                "total_outstanding": float(total_outstanding),
            }
        )

