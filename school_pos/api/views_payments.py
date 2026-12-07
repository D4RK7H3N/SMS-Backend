from .views_base import *  # noqa: F401,F403

class PaymentViewSet(CampusScopedMixin, SuperUserDeleteMixin, viewsets.ModelViewSet):
    """Payment CRUD for Miscellaneous/Laboratory/Assessment/Other (non-tuition) payments"""

    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = Payment.objects.all().select_related("student").order_by("-created_at")
        status_filter = self.request.query_params.get("status")
        search = self.request.query_params.get("search", "")
        payment_type = self.request.query_params.get("payment_type")
        student_id = self.request.query_params.get("student_id")

        if status_filter:
            queryset = queryset.filter(status=status_filter)

        if payment_type:
            queryset = queryset.filter(payment_type=payment_type)

        # Exact match on the account, so a ledger can be scoped to one student
        # without name searches catching a different student with a similar name.
        if student_id:
            queryset = queryset.filter(student_id=student_id)

        if search:
            queryset = queryset.filter(
                Q(payer_name__icontains=search)
                | Q(reference_number__icontains=search)
                | Q(student__first_name__icontains=search)
                | Q(student__last_name__icontains=search)
                | Q(student__lrn__icontains=search)
            )

        return scope_queryset(queryset, self.request.user)

    @action(detail=False, methods=["get"])
    def ledger(self, request):
        """Everything one student has paid, in one list.

        A student's money is recorded in three places - Payment rows for
        miscellaneous items and charge settlements, Sale rows for products
        bought over the counter, and TuitionPayment rows for tuition. Reading
        only Payment (as the cashier history tab used to) hid the uniforms and
        tuition a student had actually paid for, which made their ledger look
        empty next to a balance they genuinely owed.
        """
        from tuition.models import TuitionPayment as Tuition

        raw_id = request.query_params.get("student_id", "")
        try:
            student_id = int(raw_id)
        except (TypeError, ValueError):
            return Response(
                {"error": "student_id is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        student = get_object_or_404(Student, id=student_id)

        rows = []

        for p in Payment.objects.filter(student_id=student_id).select_related("student"):
            rows.append({
                "kind": "payment",
                "id": f"payment-{p.id}",
                "date": p.created_at,
                "reference": p.reference_number or f"PAY-{p.id}",
                "type": p.payment_type or "Miscellaneous",
                # Payment carries remarks, not notes.
                "description": (p.remarks or "").strip() or None,
                "method": p.payment_method,
                "amount": float(p.amount or 0),
                "status": p.status or "completed",
            })

        for s in Sale.objects.filter(student_id=student_id).prefetch_related("items__variant"):
            lines = [
                f"{it.product.name if it.product else (it.custom_item_name or 'Custom Item')}"
                + (f" ({it.size})" if it.size else "")
                for it in s.items.all()
            ]
            rows.append({
                "kind": "sale",
                "id": f"sale-{s.id}",
                "date": s.created_at,
                "reference": s.receipt_number or f"OR-{s.id}",
                "type": "POS",
                "description": ", ".join(lines) or None,
                "method": s.payment_method,
                "amount": float(s.amount_paid or 0),
                "status": s.payment_status or "paid",
            })

        for t in Tuition.objects.filter(student_id=student_id):
            rows.append({
                "kind": "tuition",
                "id": f"tuition-{t.id}",
                "date": t.payment_date or t.date,
                "reference": t.reference_number or f"RCT-{t.id}",
                "type": "Tuition",
                "description": (t.notes or t.remarks or "").strip() or None,
                "method": t.payment_method or t.method,
                "amount": float(t.amount or 0),
                "status": "paid",
            })

        # Mixed date types (datetime vs date) - normalise to ISO strings, newest first.
        def sort_key(r):
            d = r["date"]
            if d is None:
                return ""
            return d.isoformat()

        rows.sort(key=sort_key, reverse=True)

        return Response({
            "student": {
                "id": student.id,
                "name": f"{student.first_name} {student.last_name}".strip(),
                "lrn": getattr(student, "lrn", "") or "",
            },
            "transactions": rows,
            "totals": {
                "count": len(rows),
                "collected": round(sum(r["amount"] for r in rows), 2),
            },
        })

    def get_serializer_class(self):
        from .serializers import PaymentSerializer
        return PaymentSerializer

class StudentChargeViewSet(CampusScopedMixin, SuperUserDeleteMixin, viewsets.ModelViewSet):
    """Outstanding per-item balances (created when the cashier takes a partial payment)."""

    serializer_class = StudentChargeSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        from payments.models import StudentCharge as Charge

        queryset = Charge.objects.select_related("student").order_by("-created_at")

        status_filter = self.request.query_params.get("status")
        source = self.request.query_params.get("source")
        student_id = self.request.query_params.get("student")
        outstanding = self.request.query_params.get("outstanding", "").lower() == "true"

        if status_filter:
            queryset = queryset.filter(status=status_filter)
        if source:
            queryset = queryset.filter(source=source)
        if student_id:
            queryset = queryset.filter(student_id=student_id)
        if outstanding:
            queryset = queryset.exclude(status="paid")
        return scope_queryset(queryset, self.request.user)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        """Settle (part of) a charge and record the matching Payment."""
        from decimal import Decimal, InvalidOperation
        from payments.models import StudentCharge as Charge, Payment

        charge = self.get_object()

        raw = request.data.get("amount")
        if raw in (None, ""):
            return Response(
                {"error": "amount is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            amount = Decimal(str(raw))
        except (InvalidOperation, TypeError):
            return Response(
                {"error": "amount must be a number"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if amount <= 0:
            return Response(
                {"error": "amount must be greater than 0"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if amount > charge.balance:
            return Response(
                {
                    "error": f"amount exceeds the remaining balance of {charge.balance}",
                    "balance": str(charge.balance),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        method = request.data.get("payment_method") or "Cash"
        Payment.objects.create(
            campus=enforce_payment_campus(request, charge.student, request.data),
            student=charge.student,
            amount=amount,
            payment_method=method,
            payment_type=charge.item_name,
            status="completed",
            remarks=f"Settlement: {charge.item_name} x{charge.qty}",
            reference_number=request.data.get("reference_number") or None,
            created_by=request.user,
            terminal=resolve_terminal(request),
        )

        charge.amount_paid = (charge.amount_paid or 0) + amount
        charge.recompute_status()
        charge.save(update_fields=["amount_paid", "status", "updated_at"])

        return Response(
            {
                "success": True,
                "message": f"Recorded {amount} against {charge.item_name}",
                "charge": self.get_serializer(charge).data,
                "balance": str(charge.balance),
            }
        )

    @action(detail=False, methods=["get"])
    def summary(self, request):
        """Outstanding totals per student, split by source.

        grand = tuition_balance + item balances. Tuition-source charges are
        excluded from the grand total because Student.tuition_balance already
        reflects money taken against tuition, so counting both would double it.
        """
        from django.db.models import Sum
        from django.db.models.functions import Coalesce
        from payments.models import StudentCharge as Charge

        rows = (
            Charge.objects.exclude(status="paid")
            .values("student_id")
            .annotate(item_balance=Coalesce(Sum("unit_price"), 0))
        )
        # Amounts need per-row qty * unit_price - amount_paid, so compute in Python.
        per_student = {}
        for c in Charge.objects.exclude(status="paid").select_related("student"):
            entry = per_student.setdefault(
                c.student_id,
                {
                    "student_id": c.student_id,
                    "student_name": f"{c.student.first_name} {c.student.last_name}".strip(),
                    "lrn": c.student.lrn,
                    "item_balance": 0,
                    "tuition_charge_balance": 0,
                    "item_count": 0,
                    "items": [],
                },
            )
            entry["items"].append(
                {
                    "id": c.id,
                    "item_name": c.item_name,
                    "qty": c.qty,
                    "unit_price": str(c.unit_price),
                    "amount_paid": str(c.amount_paid),
                    "balance": str(c.balance),
                    "source": c.source,
                }
            )
            entry["item_count"] += 1
            if c.source == "tuition":
                entry["tuition_charge_balance"] += c.balance
            else:
                entry["item_balance"] += c.balance

        return Response(
            {
                "students": list(per_student.values()),
                "note": (
                    "grand_total = Student.tuition_balance + item_balance; "
                    "tuition_charge_balance is informational only."
                ),
            }
        )

