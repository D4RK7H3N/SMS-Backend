from .views_base import *  # noqa: F401,F403

class ProductViewSet(SuperUserDeleteMixin, viewsets.ModelViewSet):
    """Product CRUD operations"""

    # Ordered so DRF pagination is stable across pages.
    queryset = Product.objects.all().order_by("name")
    serializer_class = ProductSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["get"])
    def search(self, request):
        """Search products by name or barcode"""
        query = request.query_params.get("q", "").strip()

        if not query:
            return Response(
                {"error": "q parameter is required"}, status=status.HTTP_400_BAD_REQUEST
            )

        products = Product.objects.filter(
            Q(name__icontains=query) | Q(barcode__icontains=query)
        ).order_by("name")

        serializer = self.get_serializer(products, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def low_stock(self, request):
        """Get products with low stock (stock <= reorder_level)"""
        threshold = request.query_params.get("threshold", 10)

        try:
            threshold = int(threshold)
        except ValueError:
            threshold = 10

        products = Product.objects.filter(stock__lte=threshold).order_by(
            "stock", "name"
        )

        serializer = self.get_serializer(products, many=True)
        return Response(
            {
                "count": products.count(),
                "threshold": threshold,
                "products": serializer.data,
            }
        )

class SaleViewSet(CampusScopedMixin, SuperUserDeleteMixin, viewsets.ModelViewSet):
    """Sales management"""

    queryset = Sale.objects.all().order_by("-created_at")
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.action == "create":
            return SaleCreateSerializer
        return SaleSerializer

    def get_queryset(self):
        queryset = (
            Sale.objects.all()
            .select_related("student")
            .prefetch_related("items__product")
            .order_by("-created_at")
        )

        # Date filtering
        start_date = self.request.query_params.get("start")
        end_date = self.request.query_params.get("end")

        # Payment status filtering
        payment_status = self.request.query_params.get("payment_status")

        if start_date:
            queryset = queryset.filter(created_at__date__gte=start_date)
        if end_date:
            queryset = queryset.filter(created_at__date__lte=end_date)
        if payment_status:
            if payment_status == "pending":
                # Pending means partial or unpaid
                queryset = queryset.filter(payment_status__in=["partial", "unpaid"])
            else:
                queryset = queryset.filter(payment_status=payment_status)

        return scope_queryset(queryset, self.request.user)

    def create(self, request, *args, **kwargs):
        """Override create to return proper serialized sale"""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sale = serializer.save()
        if sale.student_id:
            sale.campus = enforce_payment_campus(request, sale.student, request.data)
        else:
            sale.campus = resolve_payment_campus(request, request.data)
        sale.save(update_fields=["campus"])
        # Attribute the sale to the register (Electron X-Device-Id) and the
        # logged-in staff account. Done post-save because the create
        # serializer builds the row itself and does not accept extra fields;
        # a missing device header just leaves terminal NULL ("Unassigned").
        sale.terminal = resolve_terminal(request)
        sale.created_by = request.user if request.user.is_authenticated else None
        # Receipt numbers are minted in the browser from a per-device counter,
        # so two registers can mint the same OR number on the same day - and a
        # duplicate makes an official receipt ambiguous. When the number is
        # missing or already taken, the server assigns one that cannot
        # collide: it is built from this sale's own id.
        if (
            not sale.receipt_number
            or Sale.objects.filter(receipt_number=sale.receipt_number)
            .exclude(id=sale.id)
            .exists()
        ):
            sale.receipt_number = (
                f"OR-{timezone.localdate().strftime('%Y%m%d')}-{sale.id:05d}"
            )
        sale.save(update_fields=["terminal", "created_by", "receipt_number"])
        # Return using SaleSerializer for proper response
        response_serializer = SaleSerializer(sale)
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        """Deleting a sale gives the stock back - the create path took a
        unit per line, so the delete path returns them."""
        from products.models import ProductVariant

        for item in instance.items.all():
            if item.variant_id is not None:
                variant = ProductVariant.objects.filter(id=item.variant_id).first()
                if variant is not None and variant.stock is not None:
                    variant.stock = variant.stock + int(item.quantity or 0)
                    variant.save(update_fields=["stock"])
            elif item.product is not None and not item.product.is_sized and item.product.stock is not None:
                item.product.stock = item.product.stock + int(item.quantity or 0)
                item.product.save(update_fields=["stock"])
        instance.delete()

    @action(detail=True, methods=["post"])
    def add_payment(self, request, pk=None):
        """Add a payment to an existing sale"""
        from decimal import Decimal

        sale = self.get_object()
        amount = request.data.get("amount")
        payment_method = request.data.get("payment_method", "cash")
        gcash_number = request.data.get("gcash_number", "")
        gcash_reference = request.data.get("gcash_reference", "")

        if not amount:
            return Response(
                {"error": "Amount is required"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            amount = Decimal(str(amount))
        except (InvalidOperation, TypeError, ValueError) as exc:
            logger.warning("[sales] invalid amount %r from user=%s: %s",
                           amount, request.user, exc)
            return Response(
                {"error": "Invalid amount"}, status=status.HTTP_400_BAD_REQUEST
            )

        if amount <= 0:
            return Response(
                {"error": "Amount must be greater than 0"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Add payment to sale
        sale.amount_paid += amount
        sale.payment_method = payment_method
        if gcash_number:
            sale.gcash_number = gcash_number
        if gcash_reference:
            sale.gcash_reference = gcash_reference

        # Update payment status
        if sale.amount_paid >= sale.total:
            sale.payment_status = "paid"
        else:
            sale.payment_status = "partial"

        sale.save()

        return Response(SaleSerializer(sale).data)

    @action(detail=False, methods=["get"])
    def pending(self, request):
        """Get all pending (partial or unpaid) sales"""
        queryset = Sale.objects.filter(
            payment_status__in=["partial", "unpaid"]
        ).order_by("-created_at")

        serializer = SaleSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def statistics(self, request):
        """Get sales statistics"""
        total_sales = Sale.objects.count()
        total_revenue = Sale.objects.aggregate(Sum("total"))["total__sum"] or 0
        total_collected = (
            Sale.objects.aggregate(Sum("amount_paid"))["amount_paid__sum"] or 0
        )
        total_pending = Sale.objects.filter(
            payment_status__in=["partial", "unpaid"]
        ).aggregate(total=Sum("total"), paid=Sum("amount_paid"))
        pending_balance = float(total_pending["total"] or 0) - float(
            total_pending["paid"] or 0
        )
        pending_count = Sale.objects.filter(
            payment_status__in=["partial", "unpaid"]
        ).count()

        return Response(
            {
                "total_sales": total_sales,
                "total_revenue": float(total_revenue),
                "total_collected": float(total_collected),
                "pending_balance": pending_balance,
                "pending_count": pending_count,
            }
        )

class TerminalViewSet(CampusScopedMixin, viewsets.ReadOnlyModelViewSet):
    """POS terminals registered from Electron device ids.

    `current` resolves the calling device from its X-Device-Id header, so the
    cashier can label receipts with the terminal name the admin set in
    Django admin. Unnamed devices report their auto-assigned Device name;
    plain-browser sessions report null.
    """

    queryset = Terminal.objects.all()
    serializer_class = TerminalSerializer
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        # The full terminal inventory (device ids, per-register takings) is
        # admin-only. `current` and `retrieve` stay open so cashier receipts
        # and the "My Terminal" card keep working.
        if self.action == "list":
            return [IsSuperUser()]
        return super().get_permissions()

    @action(detail=False, methods=["get"])
    def current(self, request):
        terminal = resolve_terminal(request)
        if terminal is None:
            return Response({"terminal": None})
        return Response(
            {
                "terminal": {
                    "id": terminal.id,
                    "device_id": terminal.device_id,
                    "name": terminal.name or None,
                }
            }
        )

class DisbursementViewSet(CampusScopedMixin, viewsets.ModelViewSet):
    """Register expenses the cashier logs as they happen.

    Cashiers see and manage only their own entries; superusers see all.
    """

    serializer_class = DisbursementSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = Disbursement.objects.all()
        if not self.request.user.is_superuser:
            qs = qs.filter(created_by=self.request.user)
        date = self.request.query_params.get("date")
        if date:
            qs = qs.filter(date=date)
        return scope_queryset(qs, self.request.user)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

class CashReportViewSet(viewsets.ViewSet):
    """Daily Collection & Disbursement Report â€” one per cashier per date.

    The clock is the cutoff: `generated_at` is the exact moment Generate is
    pressed and the window runs from the cashier's previous report's close
    (or midnight of the report date for the first one) up to that second.
    """

    permission_classes = [IsAuthenticated]

    def _period_start(self, user, report_date):
        tz = timezone.get_current_timezone()
        previous = (
            DailyCashReport.objects.filter(
                prepared_by=user, date__lt=report_date
            )
            .order_by("-date", "-generated_at")
            .first()
        )
        if previous:
            return previous.generated_at
        return timezone.make_aware(
            datetime.combine(report_date, datetime.min.time()), tz
        )

    def _denominations_total(self, denoms):
        bills = sum(
            float(denoms.get(key) or 0) * float(key)
            for key in ("1000", "500", "200", "100", "50", "20")
            if str(key) in denoms
        )
        return round(bills + float(denoms.get("coins") or 0), 2)

    def list(self, request):
        """GET /api/cash-reports/?date=YYYY-MM-DD â€” preview + saved report."""
        date_str = request.query_params.get("date")
        try:
            report_date = (
                datetime.strptime(date_str, "%Y-%m-%d").date()
                if date_str
                else timezone.localdate()
            )
        except ValueError:
            return Response({"error": "date must be YYYY-MM-DD"}, status=400)

        period_start = self._period_start(request.user, report_date)
        now = timezone.now()
        saved = DailyCashReport.objects.filter(
            prepared_by=request.user, date=report_date
        ).first()

        return Response(
            {
                "date": report_date.isoformat(),
                "period_start": period_start.isoformat(),
                "generated_at": now.isoformat(),
                "auto_collections": _collect_daily_rows(
                    request.user, period_start, now
                ),
                "disbursements": list(
                    Disbursement.objects.filter(date=report_date)
                    .filter(
                        **({} if request.user.is_superuser else {"created_by": request.user})
                    )
                    .values("id", "description", "amount")
                ),
                "saved": (
                    DailyCashReportSerializer(saved).data if saved else None
                ),
            }
        )

    def create(self, request):
        """POST /api/cash-reports/ â€” snapshot and save (overwrites same date)."""
        data = request.data or {}
        date_str = data.get("date")
        try:
            report_date = (
                datetime.strptime(date_str, "%Y-%m-%d").date()
                if date_str
                else timezone.localdate()
            )
        except ValueError:
            return Response({"error": "date must be YYYY-MM-DD"}, status=400)

        manual_rows = data.get("manual_rows") or []
        if not isinstance(manual_rows, list):
            return Response({"error": "manual_rows must be a list"}, status=400)
        denoms = data.get("denominations") or {}
        if not isinstance(denoms, dict):
            return Response({"error": "denominations must be an object"}, status=400)

        period_start = self._period_start(request.user, report_date)
        generated_at = timezone.now()

        collections = _collect_daily_rows(
            request.user, period_start, generated_at
        )
        for row in manual_rows:
            label = (row.get("description") or "").strip()
            try:
                amount = round(float(row.get("amount") or 0), 2)
            except (TypeError, ValueError):
                return Response(
                    {"error": "manual row amount must be a number"}, status=400
                )
            if label and amount:
                collections.append(
                    {
                        "description": label,
                        "amount": amount,
                        "count": 1,
                        "source": "Manual",
                    }
                )

        disb = list(
            Disbursement.objects.filter(date=report_date)
            .filter(**({} if request.user.is_superuser else {"created_by": request.user}))
            .values("description", "amount")
        )
        disb_rows = [
            {
                "description": d["description"],
                "amount": float(d["amount"]),
                "count": 1,
            }
            for d in disb
        ]

        total_collection = round(sum(r["amount"] for r in collections), 2)
        total_disbursement = round(sum(r["amount"] for r in disb_rows), 2)
        net_amount = round(total_collection - total_disbursement, 2)
        counted_total = self._denominations_total(denoms)

        report, _created = DailyCashReport.objects.update_or_create(
            prepared_by=request.user,
            date=report_date,
            defaults={
                "period_start": period_start,
                "generated_at": generated_at,
                "collections": collections,
                "disbursements": disb_rows,
                "denominations": {k: denoms[k] for k in denoms},
                "total_collection": total_collection,
                "total_disbursement": total_disbursement,
                "net_amount": net_amount,
                "counted_total": counted_total,
                "difference": round(counted_total - net_amount, 2),
            },
        )
        return Response(DailyCashReportSerializer(report).data, status=201)

class AdviserViewSet(viewsets.ModelViewSet):
    """Advisers managed from School Config; sections point at one.

    Every staff login may list (dropdowns need it); only superusers may add,
    rename or deactivate â€” the same split as the terminal inventory.
    """

    queryset = Adviser.objects.all()
    serializer_class = AdviserSerializer

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated()]
        return [IsSuperUser()]

    def get_queryset(self):
        qs = Adviser.objects.all()
        if self.request.query_params.get("all") not in ("true", "1"):
            qs = qs.filter(is_active=True)
        return qs

