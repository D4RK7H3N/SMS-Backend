from .views_base import *  # noqa: F401,F403

class DormBuildingViewSet(CampusScopedMixin, viewsets.ModelViewSet):
    """Dorm building management"""

    queryset = (
        DormBuilding.objects.filter(is_active=True)
        if hasattr(DormBuilding, "is_active")
        else DormBuilding.objects.all()
    )
    serializer_class = DormBuildingSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=True, methods=["get"])
    def rooms(self, request, pk=None):
        """Get all rooms in building"""
        building = self.get_object()
        rooms_query = building.rooms.all()
        if hasattr(DormRoom, "is_active"):
            rooms_query = rooms_query.filter(is_active=True)
        serializer = DormRoomSerializer(rooms_query, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def statistics(self, request):
        """Get dorm building statistics"""
        building_query = DormBuilding.objects.all()
        if hasattr(DormBuilding, "is_active"):
            building_query = building_query.filter(is_active=True)

        total_buildings = building_query.count()

        room_query = DormRoom.objects.all()
        if hasattr(DormRoom, "is_active"):
            room_query = room_query.filter(is_active=True)

        total_rooms = room_query.count()
        total_students = DormAssignment.objects.filter(status="Active").count()

        return Response(
            {
                "total_buildings": total_buildings,
                "total_rooms": total_rooms,
                "active_assignments": total_students,
            }
        )

class DormRoomViewSet(CampusScopedMixin, viewsets.ModelViewSet):
    """Dorm room management"""

    queryset = (
        DormRoom.objects.filter(is_active=True)
        if hasattr(DormRoom, "is_active")
        else DormRoom.objects.all()
    )
    serializer_class = DormRoomSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["get"])
    def available(self, request):
        """Get available rooms"""
        rooms_query = DormRoom.objects.all()
        if hasattr(DormRoom, "is_active"):
            rooms_query = rooms_query.filter(is_active=True)

        available_list = []
        for room in rooms_query:
            occupants = DormAssignment.objects.filter(
                room=room, status="Active"
            ).count()
            if occupants < room.capacity:
                available_list.append(room)

        serializer = DormRoomSerializer(available_list, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def by_building(self, request):
        """Get rooms filtered by building"""
        building_id = request.query_params.get("building_id")

        if not building_id:
            return Response(
                {"error": "building_id required"}, status=status.HTTP_400_BAD_REQUEST
            )

        rooms_query = DormRoom.objects.filter(building_id=building_id)
        if hasattr(DormRoom, "is_active"):
            rooms_query = rooms_query.filter(is_active=True)

        serializer = DormRoomSerializer(rooms_query, many=True)
        return Response(serializer.data)

class DormAssignmentViewSet(CampusScopedMixin, viewsets.ModelViewSet):
    """Dorm assignment management"""

    queryset = DormAssignment.objects.all()
    serializer_class = DormAssignmentSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["get"])
    def active(self, request):
        """Get active assignments"""
        assignments = DormAssignment.objects.filter(status="Active")
        serializer = DormAssignmentSerializer(assignments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def by_student(self, request):
        """Get assignments by student"""
        student_id = request.query_params.get("student_id")

        if not student_id:
            return Response(
                {"error": "student_id required"}, status=status.HTTP_400_BAD_REQUEST
            )

        assignments = DormAssignment.objects.filter(student_id=student_id)
        serializer = DormAssignmentSerializer(assignments, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def terminate(self, request, pk=None):
        """Terminate assignment"""
        assignment = self.get_object()
        assignment.date_ended = request.data.get("date_ended", datetime.now())
        assignment.status = "Terminated"
        assignment.save()

        return Response(
            {"status": "terminated", "message": "Assignment terminated successfully"},
            status=status.HTTP_200_OK,
        )

class DormPaymentViewSet(CampusScopedMixin, SuperUserDeleteMixin, viewsets.ModelViewSet):
    """Dorm payment management"""

    queryset = DormPayment.objects.all()
    serializer_class = DormPaymentSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["get"])
    def by_student(self, request):
        """Get payments by student"""
        student_id = request.query_params.get("student_id")

        if not student_id:
            return Response(
                {"error": "student_id required"}, status=status.HTTP_400_BAD_REQUEST
            )

        payments = DormPayment.objects.filter(assignment__student_id=student_id)
        serializer = DormPaymentSerializer(payments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def by_month(self, request):
        """Get payments by month"""
        month = request.query_params.get("month")
        year = request.query_params.get("year")

        if not month or not year:
            return Response(
                {"error": "month and year parameters required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payments = DormPayment.objects.filter(month_covered=month, year_covered=year)
        serializer = DormPaymentSerializer(payments, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def statistics(self, request):
        """Get payment statistics"""
        total_payments = DormPayment.objects.count()
        total_amount = DormPayment.objects.aggregate(Sum("amount"))["amount__sum"] or 0

        return Response(
            {"total_payments": total_payments, "total_amount": float(total_amount)}
        )

