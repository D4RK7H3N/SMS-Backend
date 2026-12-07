from .views_base import *  # noqa: F401,F403

class RevenueViewSet(viewsets.ViewSet):
    """Revenue dashboard and reporting"""

    permission_classes = [IsAuthenticated]

    def list(self, request):
        """Get revenue dashboard data"""
        search_query = request.query_params.get("search", "")
        revenue_type = request.query_params.get("type", "")
        payment_method = request.query_params.get("method", "")
        date_from = request.query_params.get("date_from", "")
        date_to = request.query_params.get("date_to", "")

        revenue_list = []

        # POS transactions come from the Sale itself, not from Payment rows
        # that happen to point at one. The Cashier records a product sale
        # directly, so keying off a linked Payment meant every uniform and
        # supplies sale was absent from this dashboard entirely even though
        # the money was taken. Only sales that actually collected money count.
        pos_sales = (
            Sale.objects.filter(amount_paid__gt=0)
            .select_related("student", "terminal", "created_by")
            .prefetch_related("items__product")
        )

        # Get tuition payments
        tuition_payments = TuitionPayment.objects.all().select_related(
            "student", "terminal", "created_by"
        )

        # Get assessment payments
        assessment_payments = AssessmentPayment.objects.all().select_related("student", "assessment_type")

        # Get dorm payments
        dorm_payments = DormPayment.objects.all().select_related(
            "assignment", "assignment__student", "assignment__room"
        )

        # Get tour payments
        tour_payments = TourPayment.objects.all().select_related(
            "student", "tour"
        )

        # Get graduation payments
        graduation_payments = GraduationPayment.objects.all().select_related("student", "graduation_event")

        # Get general payments (Miscellaneous, Laboratory, Assessment, Other OR walk-in payments without a sale)
        # The final clause is a backstop: rows written by older builds of the
        # Cashier page never sent payment_type and are not walk-in, so they
        # matched neither branch and vanished from Revenue entirely even though
        # the money was collected. They are recovered here, with the type parsed
        # back out of the free-text remarks ("Miscellaneous - Type - B Uniform").
        # Every Payment row not attached to a POS sale is money actually
        # collected: walk-ins, miscellaneous collections AND settlements of a
        # StudentCharge (whose payment_type is the item name, e.g. "Diploma").
        # Filtering by a fixed list of payment_types used to hide those
        # settlements from Revenue and Staff Revenue. A Payment linked to a
        # sale is already counted through Sale.amount_paid above, so it is
        # deliberately excluded here to avoid double-counting.
        general_payments = Payment.objects.filter(
            sale__isnull=True
        ).select_related("student")

        # Reports honour the same campus boundary as the rest of the API.
        campus_ids = campus_ids_for_request(request)
        pos_sales = pos_sales.filter(campus_id__in=campus_ids)
        tuition_payments = tuition_payments.filter(campus_id__in=campus_ids)
        assessment_payments = assessment_payments.filter(campus_id__in=campus_ids)
        dorm_payments = dorm_payments.filter(campus_id__in=campus_ids)
        tour_payments = tour_payments.filter(campus_id__in=campus_ids)
        graduation_payments = graduation_payments.filter(campus_id__in=campus_ids)
        general_payments = general_payments.filter(campus_id__in=campus_ids)

        # Filter POS sales
        if revenue_type == "" or revenue_type == "pos":
            if search_query:
                pos_sales = pos_sales.filter(
                    Q(customer_name__icontains=search_query)
                    | Q(student__first_name__icontains=search_query)
                    | Q(student__last_name__icontains=search_query)
                    | Q(student__lrn__icontains=search_query)
                    | Q(items__product__name__icontains=search_query)
                ).distinct()
            if payment_method:
                pos_sales = pos_sales.filter(payment_method__iexact=payment_method)
            if date_from:
                pos_sales = pos_sales.filter(created_at__date__gte=date_from)
            if date_to:
                pos_sales = pos_sales.filter(created_at__date__lte=date_to)

            for sale in pos_sales:
                if sale.student:
                    customer = f"{sale.student.first_name} {sale.student.last_name}"
                elif sale.customer_name:
                    customer = sale.customer_name
                else:
                    customer = "Walk-in Customer"

                # Get product details
                products_list = []
                for item in sale.items.all():
                    if item.product:
                        product_name = item.product.name
                    else:
                        product_name = (
                            item.custom_item_name or ""
                        ).strip() or "Custom Item"

                    products_list.append(
                        {
                            "name": product_name,
                            "quantity": item.quantity,
                            "price": float(item.price),
                            "size": item.size,
                        }
                    )

                revenue_list.append(
                    {
                        "id": sale.id,
                        "kind": "sale",
                        "entry_id": f"sale-{sale.id}",
                        "type": "POS",
                        "date": sale.created_at.isoformat(),
                        "customer": customer,
                        "amount": float(sale.amount_paid),
                        "method": sale.payment_method,
                        # The cashier's OR number; null only for sales
                        # recorded before it was stored.
                        "reference": sale.receipt_number or "-",
                        # Register that took the sale; None = "Unassigned"
                        # (old rows and plain-browser sessions).
                        "terminal": (
                            sale.terminal.name or sale.terminal.device_id
                        ) if sale.terminal else None,
                        "products": products_list,
                    }
                )

        # Filter tuition payments
        if revenue_type == "" or revenue_type == "tuition":
            if search_query:
                tuition_payments = tuition_payments.filter(
                    Q(student__first_name__icontains=search_query)
                    | Q(student__last_name__icontains=search_query)
                    | Q(student__lrn__icontains=search_query)
                )
            if payment_method:
                tuition_payments = tuition_payments.filter(method=payment_method)
            if date_from:
                tuition_payments = tuition_payments.filter(date__gte=date_from)
            if date_to:
                tuition_payments = tuition_payments.filter(date__lte=date_to)

            for payment in tuition_payments:
                customer = f"{payment.student.first_name} {payment.student.last_name}"

                revenue_list.append(
                    {
                        "id": payment.id,
                        "kind": "tuition",
                        "entry_id": f"tuition-{payment.id}",
                        "type": "Tuition",
                        "date": payment.date.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.method,
                        "reference": _or_no(payment.reference_no, payment.date, payment.id),
                        "terminal": (
                            payment.terminal.name or payment.terminal.device_id
                        ) if payment.terminal else None,
                        "products": [
                            {
                                "name": payment.remarks.strip() if payment.remarks else "Tuition Fee",
                                "quantity": 1,
                                "price": float(payment.amount),
                            }
                        ],
                    }
                )

        # Filter assessment payments
        if revenue_type == "" or revenue_type == "assessment":
            if search_query:
                assessment_payments = assessment_payments.filter(
                    Q(student__first_name__icontains=search_query)
                    | Q(student__last_name__icontains=search_query)
                    | Q(student__lrn__icontains=search_query)
                )
            if payment_method:
                assessment_payments = assessment_payments.filter(
                    payment_method=payment_method
                )
            if date_from:
                assessment_payments = assessment_payments.filter(
                    payment_date__gte=date_from
                )
            if date_to:
                assessment_payments = assessment_payments.filter(
                    payment_date__lte=date_to
                )

            for payment in assessment_payments:
                customer = f"{payment.student.first_name} {payment.student.last_name}"
                assessment_name = (
                    payment.assessment_type.name
                    if payment.assessment_type
                    else "Assessment"
                )

                revenue_list.append(
                    {
                        "id": payment.id,
                        "kind": "assessment",
                        "entry_id": f"assessment-{payment.id}",
                        "type": "Assessment",
                        "date": payment.payment_date.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.payment_method,
                        "reference": _or_no(payment.reference_number, payment.payment_date, payment.id),
                        "products": [
                            {
                                "name": assessment_name,
                                "quantity": 1,
                                "price": float(payment.amount),
                            }
                        ],
                    }
                )

        # Filter dorm payments
        if revenue_type == "" or revenue_type == "dorm":
            if search_query:
                dorm_payments = dorm_payments.filter(
                    Q(assignment__student__first_name__icontains=search_query)
                    | Q(assignment__student__last_name__icontains=search_query)
                    | Q(assignment__student__lrn__icontains=search_query)
                )
            if payment_method:
                dorm_payments = dorm_payments.filter(payment_method=payment_method)
            if date_from:
                dorm_payments = dorm_payments.filter(payment_date__gte=date_from)
            if date_to:
                dorm_payments = dorm_payments.filter(payment_date__lte=date_to)

            for payment in dorm_payments:
                customer = f"{payment.assignment.student.first_name} {payment.assignment.student.last_name}"
                dorm_info = (
                    payment.assignment.room.room_number
                    if payment.assignment.room
                    else "Dorm"
                )

                revenue_list.append(
                    {
                        "id": payment.id,
                        "kind": "dorm",
                        "entry_id": f"dorm-{payment.id}",
                        "type": "Dorm",
                        "date": payment.payment_date.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.payment_method,
                        "reference": payment.receipt_number or "-",
                        "products": [
                            {
                                "name": f"Dorm - {dorm_info} ({payment.month_covered} {payment.year_covered})",
                                "quantity": 1,
                                "price": float(payment.amount),
                            }
                        ],
                    }
                )

        # Filter tour payments
        if revenue_type == "" or revenue_type == "tour":
            if search_query:
                tour_payments = tour_payments.filter(
                    Q(student__first_name__icontains=search_query)
                    | Q(student__last_name__icontains=search_query)
                    | Q(student__lrn__icontains=search_query)
                )
            if payment_method:
                tour_payments = tour_payments.filter(method=payment_method)
            if date_from:
                tour_payments = tour_payments.filter(payment_date__gte=date_from)
            if date_to:
                tour_payments = tour_payments.filter(payment_date__lte=date_to)

            for payment in tour_payments:
                customer = f"{payment.student.first_name} {payment.student.last_name}"
                tour_name = payment.tour.name if payment.tour else "Educational Tour"

                revenue_list.append(
                    {
                        "id": payment.id,
                        "kind": "tour",
                        "entry_id": f"tour-{payment.id}",
                        "type": "Tour",
                        "date": payment.payment_date.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.method,
                        "reference": _or_no(payment.reference_number, payment.payment_date, payment.id),
                        "products": [
                            {
                                "name": tour_name,
                                "quantity": 1,
                                "price": float(payment.amount),
                            }
                        ],
                    }
                )

        # Filter graduation payments
        if revenue_type == "" or revenue_type == "graduation":
            if search_query:
                graduation_payments = graduation_payments.filter(
                    Q(student__first_name__icontains=search_query)
                    | Q(student__last_name__icontains=search_query)
                    | Q(student__lrn__icontains=search_query)
                )
            if payment_method:
                graduation_payments = graduation_payments.filter(method=payment_method)
            if date_from:
                graduation_payments = graduation_payments.filter(
                    payment_date__gte=date_from
                )
            if date_to:
                graduation_payments = graduation_payments.filter(
                    payment_date__lte=date_to
                )

            for payment in graduation_payments:
                customer = f"{payment.student.first_name} {payment.student.last_name}"
                event_name = (
                    payment.graduation_event.name
                    if payment.graduation_event
                    else "Graduation"
                )

                revenue_list.append(
                    {
                        "id": payment.id,
                        "kind": "graduation",
                        "entry_id": f"graduation-{payment.id}",
                        "type": "Graduation",
                        "date": payment.payment_date.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.method,
                        "reference": _or_no(payment.reference_number, payment.payment_date, payment.id),
                        "products": [
                            {
                                "name": event_name,
                                "quantity": 1,
                                "price": float(payment.amount),
                            }
                        ],
                    }
                )

        # Filter general payments (Miscellaneous, Laboratory, Assessment, Other)
        if revenue_type == "" or revenue_type == "general":
            if search_query:
                general_payments = general_payments.filter(
                    Q(payer_name__icontains=search_query)
                    | Q(student__first_name__icontains=search_query)
                    | Q(student__last_name__icontains=search_query)
                    | Q(student__lrn__icontains=search_query)
                )
            if payment_method:
                general_payments = general_payments.filter(payment_method=payment_method)
            if date_from:
                general_payments = general_payments.filter(created_at__date__gte=date_from)
            if date_to:
                general_payments = general_payments.filter(created_at__date__lte=date_to)

            for payment in general_payments:
                if payment.student:
                    customer = f"{payment.student.first_name} {payment.student.last_name}"
                else:
                    customer = payment.payer_name or "Walk-in"

                revenue_list.append(
                    {
                        "id": payment.id,
                        "kind": "payment",
                        "entry_id": f"payment-{payment.id}",
                        "type": payment.payment_type or "General",
                        "date": payment.created_at.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.payment_method,
                        "reference": _or_no(payment.reference_number, payment.created_at, payment.id),
                        # Needed by Staff Revenue: it scopes rows to the
                        # cashier's own register. Without this key every
                        # general payment (including charge settlements) was
                        # filtered out of that page.
                        "terminal": (
                            payment.terminal.name or payment.terminal.device_id
                        ) if payment.terminal else None,
                        "products": [
                            {
                                "name": payment.remarks.strip() if payment.remarks else payment.payment_type or "General Payment",
                                "quantity": 1,
                                "price": float(payment.amount),
                            }
                        ],
                    }
                )

        # Sort by date (newest first)
        revenue_list = sorted(revenue_list, key=lambda x: x["date"], reverse=True)

        # Calculate totals.
        # POS totals come from Sale.amount_paid so they match the transaction
        # list above; a linked-Payment basis excluded every cashier sale.
        # Uses the same filtered querysets as the list so the date range,
        # search and type filters apply to the figures, not just the rows.
        total_pos = pos_sales.aggregate(t=Sum("amount_paid"))["t"] or 0
        total_tuition = tuition_payments.aggregate(t=Sum("amount"))["t"] or 0
        total_assessment = assessment_payments.aggregate(t=Sum("amount"))["t"] or 0
        total_dorm = dorm_payments.aggregate(t=Sum("amount"))["t"] or 0
        total_tour = tour_payments.aggregate(t=Sum("amount"))["t"] or 0
        total_graduation = graduation_payments.aggregate(t=Sum("amount"))["t"] or 0
        total_general = general_payments.aggregate(t=Sum("amount"))["t"] or 0
        total_revenue = (
            total_pos
            + total_tuition
            + total_assessment
            + total_dorm
            + total_tour
            + total_graduation
            + total_general
        )

        # Revenue by terminal (POS + tuition Ã¢â‚¬â€ the two transaction kinds a
        # register actually takes). Grouped from the same filtered querysets
        # as the rows above, so date range, search and type filters apply
        # here too. Grand totals above are intentionally untouched.
        buckets = {}

        def _display_name(device_id, raw_name):
            return raw_name or (f"Device {device_id[-6:]}" if device_id else "Unassigned")

        def _staff_name(first, last, username=None):
            name = f"{first or ''} {last or ''}".strip()
            if not name:
                # Some staff accounts (e.g. admin logins) have no profile
                # name Ã¢â‚¬â€ fall back to the username so the Staff column is
                # never blank when a user is actually recorded.
                name = (username or "").strip()
            return name or None

        def _bucket(device_id, terminal_name, staff_name):
            key = device_id or "__unassigned__"
            b = buckets.setdefault(key, {
                "terminal_id": device_id,
                "terminal_name": terminal_name,
                "staff_names": [],
                "pos": Decimal("0"),
                "tuition": Decimal("0"),
                "general": Decimal("0"),
                "transactions": 0,
            })
            if staff_name and staff_name not in b["staff_names"]:
                b["staff_names"].append(staff_name)
            return b

        if revenue_type in ("", "pos"):
            for r in (
                pos_sales.values(
                    "terminal__device_id",
                    "terminal__name",
                    "created_by__first_name",
                    "created_by__last_name",
                    "created_by__username",
                )
                .annotate(pos_sum=Sum("amount_paid"), txn=Count("id"))
            ):
                device_id = r["terminal__device_id"]
                b = _bucket(
                    device_id,
                    _display_name(device_id, r["terminal__name"]),
                    _staff_name(r["created_by__first_name"], r["created_by__last_name"], r["created_by__username"]),
                )
                b["pos"] += r["pos_sum"] or Decimal("0")
                b["transactions"] += r["txn"]

        if revenue_type in ("", "tuition"):
            for r in (
                tuition_payments.values(
                    "terminal__device_id",
                    "terminal__name",
                    "created_by__first_name",
                    "created_by__last_name",
                    "created_by__username",
                )
                .annotate(tuition_sum=Sum("amount"), txn=Count("id"))
            ):
                device_id = r["terminal__device_id"]
                b = _bucket(
                    device_id,
                    _display_name(device_id, r["terminal__name"]),
                    _staff_name(r["created_by__first_name"], r["created_by__last_name"], r["created_by__username"]),
                )
                b["tuition"] += r["tuition_sum"] or Decimal("0")
                b["transactions"] += r["txn"]

        if revenue_type in ("", "general"):
            for r in (
                general_payments.values(
                    "terminal__device_id",
                    "terminal__name",
                    "created_by__first_name",
                    "created_by__last_name",
                    "created_by__username",
                )
                .annotate(general_sum=Sum("amount"), txn=Count("id"))
            ):
                device_id = r["terminal__device_id"]
                b = _bucket(
                    device_id,
                    _display_name(device_id, r["terminal__name"]),
                    _staff_name(r["created_by__first_name"], r["created_by__last_name"], r["created_by__username"]),
                )
                b["general"] += r["general_sum"] or Decimal("0")
                b["transactions"] += r["txn"]

        # "Unassigned" sorts last; the rest alphabetical so Terminal 1..N
        # read in order.
        by_terminal = sorted(
            (
                {
                    "terminal_id": b["terminal_id"],
                    "terminal_name": b["terminal_name"],
                    "staff_names": sorted(b["staff_names"]),
                    "pos": float(b["pos"]),
                    "tuition": float(b["tuition"]),
                    "general": float(b["general"]),
                    "total": float(b["pos"] + b["tuition"] + b["general"]),
                    "transactions": b["transactions"],
                }
                for b in buckets.values()
            ),
            key=lambda r: (r["terminal_name"] == "Unassigned", r["terminal_name"].lower()),
        )

        # Count transactions
        pos_count = pos_sales.count()
        tuition_count = tuition_payments.count()
        assessment_count = assessment_payments.count()
        dorm_count = dorm_payments.count()
        tour_count = tour_payments.count()
        graduation_count = graduation_payments.count()
        general_count = general_payments.count()
        total_transactions = (
            pos_count
            + tuition_count
            + assessment_count
            + dorm_count
            + tour_count
            + graduation_count
            + general_count
        )

        campus_breakdown, level_breakdown = _revenue_breakdowns([
            (pos_sales, "amount_paid", "student__level_type"),
            (tuition_payments, "amount", "student__level_type"),
            (assessment_payments, "amount", "student__level_type"),
            (dorm_payments, "amount", "assignment__student__level_type"),
            (tour_payments, "amount", "student__level_type"),
            (graduation_payments, "amount", "student__level_type"),
            (general_payments, "amount", "student__level_type"),
        ])

        return Response(
            {
                "revenue": revenue_list,
                "by_campus": campus_breakdown,
                "by_level": level_breakdown,
                # Cross-terminal aggregation is admin-only data: a cashier
                # login must not learn the takings of other registers.
                # Staff must not learn other registers' takings, but they do
                # need their OWN terminal's row ( otherwise their Revenue page
                # cards are permanently zero).
                "by_terminal": (
                    by_terminal if request.user.is_superuser
                    else [
                        t for t in by_terminal
                        if t["terminal_name"] == (
                            (lambda term: (term.name or term.device_id)
                             if term else "Unassigned")(resolve_terminal(request))
                        )
                    ]
                ),
                "totals": {
                    "total_revenue": float(total_revenue),
                    "total_pos": float(total_pos),
                    "total_tuition": float(total_tuition),
                    "total_assessment": float(total_assessment),
                    "total_dorm": float(total_dorm),
                    "total_tour": float(total_tour),
                    "total_graduation": float(total_graduation),
                    "total_general": float(total_general),
                    "total_transactions": total_transactions,
                    "pos_count": pos_count,
                    "tuition_count": tuition_count,
                    "assessment_count": assessment_count,
                    "dorm_count": dorm_count,
                    "tour_count": tour_count,
                    "graduation_count": graduation_count,
                    "general_count": general_count,
                },
            }
        )

    # Map a revenue row's `kind` to the model that actually stores it. Revenue
    # aggregates seven different tables and every one of them numbers its rows
    # from 1, so a bare id is ambiguous - id 5 could be a payment or a sale.
    REVENUE_ENTRY_MODELS = {
        "sale": ("sales.models", "Sale"),
        "payment": ("payments.models", "Payment"),
        "tuition": ("tuition.models", "TuitionPayment"),
        "assessment": ("assessment.models", "AssessmentPayment"),
        "dorm": ("dorm.models", "DormPayment"),
        "tour": ("tours.models", "TourPayment"),
        "graduation": ("graduation.models", "GraduationPayment"),
    }

    def _resolve_entry(self, request):
        """Resolve ?kind=&id= to a model instance, or return an error Response."""
        kind = request.query_params.get("kind") or request.data.get("kind")
        raw_id = request.query_params.get("id") or request.data.get("id")
        target = self.REVENUE_ENTRY_MODELS.get(kind)
        if target is None:
            return None, Response(
                {"error": f"Unknown revenue entry kind '{kind}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            pk = int(raw_id)
        except (TypeError, ValueError):
            return None, Response(
                {"error": "A numeric id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        module_path, model_name = target
        model = getattr(import_module(module_path), model_name)
        obj = model.objects.filter(pk=pk).first()
        if obj is None:
            return None, Response(
                {"error": f"No {kind} entry with id {pk}."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return obj, None

    @action(detail=False, methods=["patch", "delete"], url_path="entry")
    def entry(self, request):
        """Edit or remove a single revenue entry, addressed by ?kind=&id=.

        One action rather than two: separate @action methods sharing a
        url_path collide on the same route and DRF silently keeps only one, so
        PATCH came back 405 Method Not Allowed.

        PATCH corrects descriptive fields. The amount is deliberately not
        editable - changing it would rewrite financial history with no
        matching payment row, so a wrong amount should be deleted and
        re-entered instead.
        DELETE removes a mistyped entry; it disappears from Revenue, the
        cashier ledger and the SOA payment history together.
        """
        obj, error = self._resolve_entry(request)
        if error:
            return error

        kind = request.query_params.get("kind") or request.data.get("kind")

        if request.method == "DELETE":
            label = getattr(obj, "item_name", None) or str(obj)
            obj.delete()
            # Through the logger, not print(): the Windows console codepage
            # cannot encode the peso sign in a label, which raised
            # UnicodeEncodeError AFTER the delete had committed - so the
            # caller saw a 500 for a deletion that had actually happened.
            logger.info("[revenue] %s deleted %s entry %r", request.user, kind, label)
            return Response({"success": True, "kind": kind, "deleted": True})

        changed = {}
        for field in ("payment_method", "method", "notes", "remarks",
                      "reference_number", "payment_type", "status"):
            if field in request.data and hasattr(obj, field):
                value = request.data[field]
                setattr(obj, field, value)
                changed[field] = value
        if not changed:
            return Response(
                {"error": "No editable fields supplied."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        obj.save()
        return Response({
            "success": True,
            "kind": kind,
            "id": obj.pk,
            "changed": changed,
        })

    @action(detail=False, methods=["get"])
    def report(self, request):
        """Generate revenue report"""
        from django.utils import timezone
        from datetime import timedelta

        date_from = request.query_params.get("date_from", "")
        date_to = request.query_params.get("date_to", "")
        report_type = request.query_params.get("type", "all")

        # Parse dates and set defaults.
        # These boundaries must be LOCAL dates. USE_TZ=True means a
        # `created_at__date` lookup buckets rows by TIME_ZONE (Asia/Manila),
        # while timezone.now() is UTC - so computing "today" from UTC made
        # every sale after 16:00 Manila land on tomorrow's bucket and fall
        # outside the window. Local dates keep the two in step.
        local_today = timezone.localtime().date()

        if date_from:
            start_date = datetime.strptime(date_from, "%Y-%m-%d").date()
        else:
            start_date = local_today.replace(day=1)
            date_from = start_date.strftime("%Y-%m-%d")

        if date_to:
            end_date = datetime.strptime(date_to, "%Y-%m-%d").date()
            end_date = end_date + timedelta(days=1)
        else:
            end_date = local_today + timedelta(days=1)
            date_to = (end_date - timedelta(days=1)).strftime("%Y-%m-%d")

        # Initialize data
        pos_sales_list = []
        tuition_payments_list = []
        assessment_payments_list = []
        dorm_payments_list = []
        tour_payments_list = []
        graduation_payments_list = []
        general_payments_list = []

        # Get POS Sales
        if report_type in ["all", "pos"]:
            pos_sales_query = (
                Sale.objects.filter(
                    amount_paid__gt=0,
                    created_at__date__gte=start_date,
                    created_at__date__lt=end_date,
                )
                .select_related("student")
                .prefetch_related("payments", "items__product")
                .order_by("-created_at")
            )

            for sale in pos_sales_query:
                if sale.student:
                    customer = f"{sale.student.first_name} {sale.student.last_name}"
                elif sale.customer_name:
                    customer = sale.customer_name
                else:
                    customer = "Walk-in Customer"

                payment_method = "N/A"
                if sale.payments.exists():
                    payment_method = sale.payments.first().payment_method

                # Get product details
                products_list = []
                for item in sale.items.all():
                    if item.product:
                        product_name = item.product.name
                    elif item.custom_item_name:
                        product_name = item.custom_item_name
                    else:
                        product_name = "Custom Item"

                    products_list.append(
                        {
                            "name": product_name,
                            "quantity": item.quantity,
                            "price": float(item.price),
                        }
                    )

                pos_sales_list.append(
                    {
                        "id": sale.id,
                        "date": sale.created_at.isoformat(),
                        "customer": customer,
                        # amount_paid, not total: these must agree with
                        # /api/revenue/, which reports cash actually taken.
                        "amount": float(sale.amount_paid),
                        "method": payment_method,
                        "reference": sale.receipt_number or "-",
                        "products": products_list,
                    }
                )

            pos_sales_total = (
                pos_sales_query.aggregate(total=Sum("amount_paid"))["total"] or 0
            )
        else:
            pos_sales_total = 0

        # Get Tuition Payments
        if report_type in ["all", "tuition"]:
            tuition_payments_query = (
                TuitionPayment.objects.filter(date__gte=start_date, date__lt=end_date)
                .select_related("student")
                .order_by("-date")
            )

            for payment in tuition_payments_query:
                tuition_payments_list.append(
                    {
                        "id": payment.id,
                        "date": payment.date.isoformat(),
                        "customer": f"{payment.student.first_name} {payment.student.last_name}",
                        "amount": float(payment.amount),
                        "method": payment.method,
                        "reference": _or_no(payment.reference_no, payment.date, payment.id),
                    }
                )

            tuition_payments_total = (
                tuition_payments_query.aggregate(total=Sum("amount"))["total"] or 0
            )
        else:
            tuition_payments_total = 0

        # Get Assessment Payments
        if report_type in ["all", "assessment"]:
            assessment_payments_query = (
                AssessmentPayment.objects.filter(
                    payment_date__gte=start_date, payment_date__lt=end_date
                )
                .select_related("student", "assessment_type")
                .order_by("-payment_date")
            )

            for payment in assessment_payments_query:
                assessment_payments_list.append(
                    {
                        "id": payment.id,
                        "date": payment.payment_date.isoformat(),
                        "customer": f"{payment.student.first_name} {payment.student.last_name}",
                        "amount": float(payment.amount),
                        "method": payment.payment_method,
                        "reference": _or_no(payment.reference_number, payment.payment_date, payment.id),
                        "assessment_type": payment.assessment_type.name,
                    }
                )

            assessment_payments_total = (
                assessment_payments_query.aggregate(total=Sum("amount"))["total"] or 0
            )
        else:
            assessment_payments_total = 0

        # Get Dorm Payments
        if report_type in ["all", "dorm"]:
            dorm_payments_query = (
                DormPayment.objects.filter(
                    payment_date__gte=start_date, payment_date__lt=end_date
                )
                .select_related("assignment", "assignment__student", "assignment__room")
                .order_by("-payment_date")
            )

            for payment in dorm_payments_query:
                dorm_info = (
                    payment.assignment.room.room_number
                    if payment.assignment.room
                    else "Dorm"
                )
                dorm_payments_list.append(
                    {
                        "id": payment.id,
                        "date": payment.payment_date.isoformat(),
                        "customer": f"{payment.assignment.student.first_name} {payment.assignment.student.last_name}",
                        "amount": float(payment.amount),
                        "method": payment.payment_method,
                        "reference": payment.receipt_number or "-",
                        "dorm_info": f"{dorm_info} ({payment.month_covered} {payment.year_covered})",
                    }
                )

            dorm_payments_total = (
                dorm_payments_query.aggregate(total=Sum("amount"))["total"] or 0
            )
        else:
            dorm_payments_total = 0

        # Get Tour Payments
        if report_type in ["all", "tour"]:
            tour_payments_query = (
                TourPayment.objects.filter(
                    payment_date__gte=start_date, payment_date__lt=end_date
                )
                .select_related("student", "tour")
                .order_by("-payment_date")
            )

            for payment in tour_payments_query:
                tour_name = payment.tour.name if payment.tour else "Educational Tour"
                tour_payments_list.append(
                    {
                        "id": payment.id,
                        "date": payment.payment_date.isoformat(),
                        "customer": f"{payment.student.first_name} {payment.student.last_name}",
                        "amount": float(payment.amount),
                        "method": payment.method,
                        "reference": _or_no(payment.reference_number, payment.payment_date, payment.id),
                        "tour_name": tour_name,
                    }
                )

            tour_payments_total = (
                tour_payments_query.aggregate(total=Sum("amount"))["total"] or 0
            )
        else:
            tour_payments_total = 0

        # Get Graduation Payments
        if report_type in ["all", "graduation"]:
            graduation_payments_query = (
                GraduationPayment.objects.filter(
                    payment_date__gte=start_date, payment_date__lt=end_date
                )
                .select_related("student", "graduation_event")
                .order_by("-payment_date")
            )

            for payment in graduation_payments_query:
                event_name = (
                    payment.graduation_event.name
                    if payment.graduation_event
                    else "Graduation"
                )
                graduation_payments_list.append(
                    {
                        "id": payment.id,
                        "date": payment.payment_date.isoformat(),
                        "customer": f"{payment.student.first_name} {payment.student.last_name}",
                        "amount": float(payment.amount),
                        "method": payment.method,
                        "reference": _or_no(payment.reference_number, payment.payment_date, payment.id),
                        "event_name": event_name,
                    }
                )

            graduation_payments_total = (
                graduation_payments_query.aggregate(total=Sum("amount"))["total"] or 0
            )
        else:
            graduation_payments_total = 0

        # Get General Payments (Miscellaneous, Laboratory, Assessment, Other)
        if report_type in ["all", "general"]:
            general_payments_query = (
                Payment.objects.filter(
                    created_at__gte=start_date,
                    created_at__lt=end_date,
                ).filter(
                    Q(payment_type__in=['Miscellaneous', 'Laboratory', 'Assessment', 'Other', 'Graduation'])
                    | Q(is_walk_in=True, sale__isnull=True)
                )
                .select_related("student")
                .order_by("-created_at")
            )

            for payment in general_payments_query:
                if payment.student:
                    customer = f"{payment.student.first_name} {payment.student.last_name}"
                else:
                    customer = payment.payer_name or "Walk-in"

                general_payments_list.append(
                    {
                        "id": payment.id,
                        "date": payment.created_at.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.payment_method,
                        "reference": _or_no(payment.reference_number, payment.created_at, payment.id),
                        "payment_type": payment.payment_type or "General",
                        "is_walk_in": payment.is_walk_in,
                        "remarks": payment.remarks,
                    }
                )

            general_payments_total = (
                general_payments_query.aggregate(total=Sum("amount"))["total"] or 0
            )
        else:
            general_payments_total = 0

        # Calculate grand total
        grand_total = (
            pos_sales_total
            + tuition_payments_total
            + assessment_payments_total
            + dorm_payments_total
            + tour_payments_total
            + graduation_payments_total
            + general_payments_total
        )

        # Count transactions
        pos_count = len(pos_sales_list)
        tuition_count = len(tuition_payments_list)
        assessment_count = len(assessment_payments_list)
        dorm_count = len(dorm_payments_list)
        tour_count = len(tour_payments_list)
        graduation_count = len(graduation_payments_list)
        general_count = len(general_payments_list)
        total_transactions = (
            pos_count
            + tuition_count
            + assessment_count
            + dorm_count
            + tour_count
            + graduation_count
            + general_count
        )

        return Response(
            {
                "pos_sales": pos_sales_list,
                "tuition_payments": tuition_payments_list,
                "assessment_payments": assessment_payments_list,
                "dorm_payments": dorm_payments_list,
                "tour_payments": tour_payments_list,
                "graduation_payments": graduation_payments_list,
                "general_payments": general_payments_list,
                "totals": {
                    "pos_sales_total": float(pos_sales_total),
                    "tuition_payments_total": float(tuition_payments_total),
                    "assessment_payments_total": float(assessment_payments_total),
                    "dorm_payments_total": float(dorm_payments_total),
                    "tour_payments_total": float(tour_payments_total),
                    "graduation_payments_total": float(graduation_payments_total),
                    "general_payments_total": float(general_payments_total),
                    "grand_total": float(grand_total),
                    "pos_count": pos_count,
                    "tuition_count": tuition_count,
                    "assessment_count": assessment_count,
                    "dorm_count": dorm_count,
                    "tour_count": tour_count,
                    "graduation_count": graduation_count,
                    "general_count": general_count,
                    "total_transactions": total_transactions,
                },
                "date_from": date_from,
                "date_to": date_to,
                "report_type": report_type,
                "generated_date": timezone.now().isoformat(),
            }
        )

