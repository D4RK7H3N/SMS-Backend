from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.authtoken.models import Token
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from datetime import datetime
from decimal import Decimal
from openpyxl import load_workbook
import io

from students.models import Student, StudentDocument, StudentData
from dorm.models import DormBuilding, DormRoom, DormAssignment, DormPayment
from sales.models import Sale, SaleItem
from products.models import Product
from tuition.models import TuitionFeeStructure, TuitionPayment
from assessment.models import AssessmentType, StudentAssessment, AssessmentPayment
from tours.models import EducationalTour, TourEnrollment, TourPayment
from graduation.models import GraduationEvent, StudentGraduation, GraduationPayment
from payments.models import Payment
from .serializers import (
    StudentSerializer,
    StudentDetailSerializer,
    StudentDocumentSerializer,
    StudentDataSerializer,
    DormBuildingSerializer,
    DormRoomSerializer,
    DormAssignmentSerializer,
    DormPaymentSerializer,
    ProductSerializer,
    SaleSerializer,
    SaleCreateSerializer,
    TuitionPaymentSerializer,
    AssessmentTypeSerializer,
    StudentAssessmentSerializer,
    AssessmentPaymentSerializer,
    EducationalTourSerializer,
    TourEnrollmentSerializer,
    TourPaymentSerializer,
    GraduationEventSerializer,
    StudentGraduationSerializer,
    GraduationPaymentSerializer,
)


class LoginViewSet(viewsets.ViewSet):
    """User login endpoint with case-insensitive username support"""

    permission_classes = [AllowAny]

    @action(detail=False, methods=["post"])
    def login(self, request):
        username = request.data.get("username", "").strip()
        password = request.data.get("password", "").strip()

        if not username or not password:
            return Response(
                {"error": "Username and password required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # FIXED: Case-insensitive username lookup
        try:
            # Find user with case-insensitive username
            user_obj = User.objects.get(username__iexact=username)

            # Authenticate with the ACTUAL username (case-sensitive stored version)
            user = authenticate(request, username=user_obj.username, password=password)

            if user is None:
                return Response(
                    {"error": "Invalid credentials"},
                    status=status.HTTP_401_UNAUTHORIZED,
                )

            # Create or get token
            token, _ = Token.objects.get_or_create(user=user)

            return Response(
                {
                    "token": token.key,
                    "user": {
                        "id": user.id,
                        "username": user.username,
                        "email": user.email,
                        "is_staff": user.is_staff,
                        "is_superuser": user.is_superuser,
                    },
                },
                status=status.HTTP_200_OK,
            )

        except User.DoesNotExist:
            return Response(
                {"error": "Invalid credentials"}, status=status.HTTP_401_UNAUTHORIZED
            )
        except User.MultipleObjectsReturned:
            # Handle edge case of duplicate usernames
            return Response(
                {"error": "Multiple users found. Please contact admin."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], permission_classes=[IsAuthenticated])
    def profile(self, request):
        """Get current user profile"""
        user = request.user
        return Response(
            {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "is_staff": user.is_staff,
                "is_superuser": user.is_superuser,
                "date_joined": user.date_joined,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["patch"], permission_classes=[IsAuthenticated])
    def update_profile(self, request):
        """Update current user profile"""
        user = request.user

        # Update allowed fields
        if "email" in request.data:
            user.email = request.data["email"]
        if "first_name" in request.data:
            user.first_name = request.data["first_name"]
        if "last_name" in request.data:
            user.last_name = request.data["last_name"]

        user.save()

        return Response(
            {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "is_staff": user.is_staff,
                "is_superuser": user.is_superuser,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated])
    def change_password(self, request):
        """Change user password"""
        user = request.user
        old_password = request.data.get("old_password")
        new_password = request.data.get("new_password")

        if not old_password or not new_password:
            return Response(
                {"error": "Both old_password and new_password are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Verify old password
        if not user.check_password(old_password):
            return Response(
                {"error": "Current password is incorrect"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Set new password
        user.set_password(new_password)
        user.save()

        # Update token
        Token.objects.filter(user=user).delete()
        token = Token.objects.create(user=user)

        return Response(
            {"message": "Password changed successfully", "token": token.key},
            status=status.HTTP_200_OK,
        )


class StudentViewSet(viewsets.ModelViewSet):
    """Student CRUD operations"""

    queryset = Student.objects.all()
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = Student.objects.all()

        # Check if we should include dropout/inactive students
        include_inactive = (
            self.request.query_params.get("include_inactive", "false").lower() == "true"
        )

        if not include_inactive:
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
                | Q(student_id__icontains=search)
            )

        return queryset

    def get_serializer_class(self):
        if self.action == "retrieve":
            return StudentDetailSerializer
        return StudentSerializer

    def perform_update(self, serializer):
        """Override update to handle tuition fees upon promotion"""
        instance = serializer.instance

        # Capture old state
        old_shs_grade = instance.shs_grade
        old_college_year = instance.college_year

        # Save updates
        student = serializer.save()

        # Check for promotion and update tuition automatically
        try:
            # Grade 11 -> 12
            if student.level_type == "SHS":
                if old_shs_grade == "11" and student.shs_grade == "12":
                    current_balance = (
                        Decimal(str(student.tuition_balance))
                        if student.tuition_balance
                        else Decimal("0")
                    )

                    # Only add tuition if student was a payee in Grade 11 (had any balance)
                    # OR if they have paid something (total_paid > 0)
                    # Non-payee students (balance = 0 and no payments) remain non-payee
                    was_payee = current_balance > 0 or (
                        hasattr(student, "tuition_fee")
                        and student.tuition_fee
                        and student.tuition_fee > 0
                    )

                    if was_payee:
                        additional = Decimal("11000")
                        student.tuition_balance = current_balance + additional
                        student.enrollment_status = "Continuing"
                        student.save()
                    else:
                        # Non-payee remains non-payee, just update status
                        student.enrollment_status = "Continuing"
                        student.save()

            # Bundled Year 1 -> 2
            elif student.level_type == "BUN":
                if old_college_year == "1" and student.college_year == "2":
                    current_balance = (
                        Decimal(str(student.tuition_balance))
                        if student.tuition_balance
                        else Decimal("0")
                    )

                    # Only add tuition if student was a payee in Year 1
                    was_payee = current_balance > 0 or (
                        hasattr(student, "tuition_fee")
                        and student.tuition_fee
                        and student.tuition_fee > 0
                    )

                    if was_payee:
                        additional = Decimal("16000")
                        student.tuition_balance = current_balance + additional
                        student.enrollment_status = "Continuing"
                        student.save()
                    else:
                        # Non-payee remains non-payee, just update status
                        student.enrollment_status = "Continuing"
                        student.save()
        except Exception as e:
            # Log error but don't fail the update request
            print(f"Error auto-updating tuition during promotion: {e}")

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
        total_students = Student.objects.count()

        # Safe query for enrollment_status
        active_students = (
            Student.objects.filter(enrollment_status="Active").count()
            if hasattr(Student, "enrollment_status")
            else 0
        )

        active_dorm = DormAssignment.objects.filter(status="Active").count()

        # Safe query for tuition_balance
        total_balance = (
            Student.objects.aggregate(Sum("tuition_balance"))["tuition_balance__sum"]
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
        student = self.get_object()
        reason = request.data.get("reason", "")

        student.status = "Drop-out"
        student.save()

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
        student = self.get_object()

        student.status = "Active"
        student.save()

        return Response(
            {
                "success": True,
                "message": f"Student {student.lrn} reinstated successfully",
            }
        )

    @action(detail=False, methods=["get"])
    def promotion_preview(self, request):
        """Preview students eligible for promotion"""
        promote_type = request.query_params.get("type", "all")

        preview = {
            "shs_grade_11": [],
            "shs_grade_12": [],
            "bundled_year_1": [],
            "bundled_year_2": [],
        }

        if promote_type in ["shs", "all"]:
            # Grade 11 -> Grade 12
            grade_11 = (
                Student.objects.filter(level_type="SHS", shs_grade="11")
                .exclude(enrollment_status="Graduated")
                .values(
                    "id", "first_name", "last_name", "lrn", "section", "track_strand"
                )
            )
            preview["shs_grade_11"] = list(grade_11)

            # Grade 12 -> Graduated
            grade_12 = (
                Student.objects.filter(level_type="SHS", shs_grade="12")
                .exclude(enrollment_status="Graduated")
                .values(
                    "id", "first_name", "last_name", "lrn", "section", "track_strand"
                )
            )
            preview["shs_grade_12"] = list(grade_12)

        if promote_type in ["bundled", "all"]:
            # Bundled Year 1 -> Year 2
            year_1 = (
                Student.objects.filter(level_type="BUN", college_year="1")
                .exclude(enrollment_status="Graduated")
                .values(
                    "id", "first_name", "last_name", "lrn", "section", "track_strand"
                )
            )
            preview["bundled_year_1"] = list(year_1)

            # Bundled Year 2 -> Graduated
            year_2 = (
                Student.objects.filter(level_type="BUN", college_year="2")
                .exclude(enrollment_status="Graduated")
                .values(
                    "id", "first_name", "last_name", "lrn", "section", "track_strand"
                )
            )
            preview["bundled_year_2"] = list(year_2)

        return Response(
            {
                "preview": preview,
                "counts": {
                    "shs_grade_11_to_12": len(preview["shs_grade_11"]),
                    "shs_grade_12_to_graduate": len(preview["shs_grade_12"]),
                    "bundled_year_1_to_2": len(preview["bundled_year_1"]),
                    "bundled_year_2_to_graduate": len(preview["bundled_year_2"]),
                },
            }
        )

    @action(detail=False, methods=["post"])
    def promote_students(self, request):
        """Promote students to next year level"""
        promote_type = request.data.get("type", "all")
        promoted_count = 0
        graduated_count = 0

        try:
            if promote_type in ["shs", "all"]:
                # Grade 11 -> Grade 12
                grade_11_students = Student.objects.filter(
                    level_type="SHS", shs_grade="11"
                ).exclude(enrollment_status="Graduated")

                for student in grade_11_students:
                    student.shs_grade = "12"
                    student.current_grade_level = "Grade 12"
                    student.enrollment_status = "Continuing"

                    # Add Grade 12 tuition (11,000 for Continuing SHS)
                    # Use Decimal for accurate currency calculation
                    try:
                        current_balance = (
                            Decimal(str(student.tuition_balance))
                            if student.tuition_balance
                            else Decimal("0")
                        )
                        additional_tuition = Decimal("11000")
                        student.tuition_balance = current_balance + additional_tuition
                    except Exception as e:
                        # Fallback if there's any issue with decimal conversion
                        print(f"Error updating tuition for {student.lrn}: {e}")
                        # If current balance is invalid, just set to the new tuition
                        student.tuition_balance = 11000

                    student.save()
                    promoted_count += 1

                # Grade 12 -> Graduated
                grade_12_students = Student.objects.filter(
                    level_type="SHS", shs_grade="12"
                ).exclude(enrollment_status="Graduated")

                for student in grade_12_students:
                    student.enrollment_status = "Graduated"
                    student.save()
                    graduated_count += 1

            if promote_type in ["bundled", "all"]:
                # Bundled Year 1 -> Year 2
                year_1_students = Student.objects.filter(
                    level_type="BUN", college_year="1"
                ).exclude(enrollment_status="Graduated")

                for student in year_1_students:
                    student.college_year = "2"
                    student.current_grade_level = "Bundled Year 2"
                    student.enrollment_status = "Continuing"

                    # Add Year 2 tuition (16,000 for Continuing Bundled)
                    try:
                        current_balance = (
                            Decimal(str(student.tuition_balance))
                            if student.tuition_balance
                            else Decimal("0")
                        )
                        additional_tuition = Decimal("16000")
                        student.tuition_balance = current_balance + additional_tuition
                    except Exception as e:
                        # Fallback
                        print(f"Error updating tuition for {student.lrn}: {e}")
                        student.tuition_balance = 16000

                    student.save()
                    promoted_count += 1

                # Bundled Year 2 -> Graduated
                year_2_students = Student.objects.filter(
                    level_type="BUN", college_year="2"
                ).exclude(enrollment_status="Graduated")

                for student in year_2_students:
                    student.enrollment_status = "Graduated"
                    student.save()
                    graduated_count += 1

            return Response(
                {
                    "success": True,
                    "message": f"Successfully promoted {promoted_count} students and graduated {graduated_count} students",
                    "promoted_count": promoted_count,
                    "graduated_count": graduated_count,
                }
            )

        except Exception as e:
            return Response(
                {"success": False, "error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["post"])
    def bulk_upload(self, request):
        """Upload students from Excel file"""

        file = request.FILES.get("file")
        if not file:
            return Response(
                {"success": False, "error": "No file provided"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not file.name.endswith((".xlsx", ".xls")):
            return Response(
                {
                    "success": False,
                    "error": "Please upload an Excel file (.xlsx or .xls)",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            # Load the workbook
            if file.name.endswith(".xlsx"):
                workbook = load_workbook(io.BytesIO(file.read()))
            else:
                return Response(
                    {"success": False, "error": "Only .xlsx files are supported"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Try to get the "Student Data Enrollment" sheet, fallback to active sheet
            if "Student Data Enrollment" in workbook.sheetnames:
                sheet = workbook["Student Data Enrollment"]
            else:
                sheet = workbook.active

            # Get headers from first row
            headers = []
            for cell in sheet[1]:
                if cell.value:
                    headers.append(str(cell.value).strip().lower())

            if not headers:
                return Response(
                    {"success": False, "error": "No headers found in the first row"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            created_count = 0
            updated_count = 0
            errors = []
            skipped_count = 0

            for row_num, row in enumerate(
                sheet.iter_rows(min_row=2, values_only=False), start=2
            ):
                try:
                    row_data = {}
                    for idx, header in enumerate(headers):
                        if idx < len(row):
                            cell_value = row[idx].value
                            row_data[header] = (
                                cell_value if cell_value is not None else ""
                            )

                    # Extract fields - support multiple header variations
                    # Debug: Print first row's data to help diagnose issues
                    if row_num == 2 and not errors:
                        print(
                            f"DEBUG Row {row_num} headers: {list(row_data.keys())[:5]}"
                        )

                    lrn = str(
                        row_data.get("lrn", "") or row_data.get("student_id", "")
                    ).strip()
                    first_name = str(
                        row_data.get("firstname", "")
                        or row_data.get("first_name", "")
                        or row_data.get("first name", "")
                    ).strip()
                    last_name = str(
                        row_data.get("lastname", "")
                        or row_data.get("last_name", "")
                        or row_data.get("last name", "")
                    ).strip()
                    middle_name = str(
                        row_data.get("middle", "")
                        or row_data.get("middlename", "")
                        or row_data.get("middle_name", "")
                        or row_data.get("middle name", "")
                    ).strip()
                    grade_level = str(
                        row_data.get("gradelevel", "")
                        or row_data.get("grade_level", "")
                        or row_data.get("grade/year level", "")
                        or row_data.get("grade", "")
                    ).strip()
                    level_type = (
                        str(
                            row_data.get("leveltype", "")
                            or row_data.get("level_type", "")
                            or row_data.get("level type (shs/col/bun)", "")
                            or row_data.get("level", "")
                        )
                        .strip()
                        .upper()
                    )
                    enrollment_status = str(
                        row_data.get("status", "")
                        or row_data.get("enrollment_status", "")
                        or row_data.get("enrollment status", "")
                        or "New"
                    ).strip()
                    track_strand = str(
                        row_data.get("track_strand", "")
                        or row_data.get("track/course code", "")
                        or row_data.get("strand", "")
                        or row_data.get("track", "")
                    ).strip()
                    section = str(row_data.get("section", "")).strip()
                    tuition = str(
                        row_data.get("tuition", "")
                        or row_data.get("tuition_balance", "")
                        or row_data.get("tuition fee (grade 11 & 12 only)", "")
                    ).strip()

                    # Debug: Print extracted values for first row
                    if row_num == 2 and not errors:
                        print(
                            f"DEBUG Row {row_num} extracted: LRN={lrn}, First={first_name}, Last={last_name}"
                        )

                    # Skip empty rows
                    if not lrn and not last_name and not first_name:
                        skipped_count += 1
                        continue

                    # Validate required fields
                    if not lrn or not last_name or not first_name:
                        errors.append(
                            f"Row {row_num}: Missing required fields (LRN='{lrn}', FirstName='{first_name}', LastName='{last_name}')"
                        )
                        continue

                    # Validate level type
                    if level_type and level_type not in ["SHS", "COL", "BUN"]:
                        errors.append(
                            f"Row {row_num}: Invalid level type '{level_type}'"
                        )
                        continue

                    if not level_type:
                        level_type = "SHS"  # Default

                    # Validate enrollment status
                    valid_statuses = ["New", "Continuing", "Transferee", "ALS Graduate"]
                    if enrollment_status not in valid_statuses:
                        enrollment_status = "New"

                    # Calculate tuition balance
                    tuition_balance = 0
                    if tuition:
                        try:
                            tuition_balance = float(tuition)
                        except ValueError:
                            pass
                    else:
                        if enrollment_status == "New":
                            tuition_balance = 0
                        elif enrollment_status == "Transferee":
                            if level_type == "BUN":
                                tuition_balance = round(16000 * 0.7)
                            elif level_type == "SHS":
                                tuition_balance = round(11000 * 0.7)
                        else:  # Continuing, ALS Graduate
                            if level_type == "BUN":
                                tuition_balance = 16000
                            elif level_type == "SHS":
                                tuition_balance = 11000

                    # Determine SHS grade or college year
                    shs_grade = None
                    college_year = None
                    if level_type == "SHS":
                        if "12" in str(grade_level):
                            shs_grade = "12"
                        else:
                            shs_grade = "11"
                    elif level_type in ["BUN", "COL"]:
                        if "2" in str(grade_level):
                            college_year = "2"
                        elif "3" in str(grade_level):
                            college_year = "3"
                        elif "4" in str(grade_level):
                            college_year = "4"
                        else:
                            college_year = "1"

                    # Create or update student
                    student, created = Student.objects.update_or_create(
                        lrn=lrn,
                        defaults={
                            "first_name": first_name,
                            "last_name": last_name,
                            "middle_name": middle_name,
                            "level_type": level_type,
                            "enrollment_status": enrollment_status,
                            "tuition_balance": tuition_balance,
                            "shs_grade": shs_grade,
                            "college_year": college_year,
                            "track_strand": track_strand if track_strand else None,
                            "section": section if section else None,
                            "current_grade_level": grade_level if grade_level else None,
                        },
                    )

                    if created:
                        created_count += 1
                    else:
                        updated_count += 1

                except Exception as e:
                    errors.append(f"Row {row_num}: {str(e)}")

            return Response(
                {
                    "success": True,
                    "message": f"Successfully processed {created_count + updated_count} students",
                    "created_count": created_count,
                    "updated_count": updated_count,
                    "skipped_count": skipped_count,
                    "total_rows_processed": row_num - 1,
                    "errors": errors[:20] if errors else [],  # Limit errors to first 20
                }
            )

        except Exception as e:
            return Response(
                {"success": False, "error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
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
        """Test endpoint to debug Excel uploads"""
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


class StudentDocumentViewSet(viewsets.ModelViewSet):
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


class DormBuildingViewSet(viewsets.ModelViewSet):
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


class DormRoomViewSet(viewsets.ModelViewSet):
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


class DormAssignmentViewSet(viewsets.ModelViewSet):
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


class DormPaymentViewSet(viewsets.ModelViewSet):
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


class ProductViewSet(viewsets.ModelViewSet):
    """Product CRUD operations"""

    queryset = Product.objects.all()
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


class SaleViewSet(viewsets.ModelViewSet):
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

        return queryset

    def create(self, request, *args, **kwargs):
        """Override create to return proper serialized sale"""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sale = serializer.save()
        # Return using SaleSerializer for proper response
        response_serializer = SaleSerializer(sale)
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)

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
        except:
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


class TuitionPaymentViewSet(viewsets.ModelViewSet):
    """Tuition payment management - handles payments and updates student balance"""

    queryset = TuitionPayment.objects.all().order_by("-date")
    serializer_class = TuitionPaymentSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        """Create a tuition payment and update student balance"""
        from django.db import transaction

        student_id = request.data.get("student_id")
        amount = request.data.get("amount")
        payment_method = request.data.get("payment_method", "Cash")
        description = request.data.get("description", "")
        gcash_number = request.data.get("gcash_number", "")
        gcash_reference = request.data.get("gcash_reference", "")
        check_number = request.data.get("check_number", "")
        check_bank = request.data.get("check_bank", "")

        if not student_id or not amount:
            return Response(
                {"error": "student_id and amount are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            amount = Decimal(str(amount))
        except:
            return Response(
                {"error": "Invalid amount"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            student = Student.objects.get(id=student_id)
        except Student.DoesNotExist:
            return Response(
                {"error": "Student not found"}, status=status.HTTP_404_NOT_FOUND
            )

        # Store previous balance for receipt
        previous_balance = float(student.tuition_balance)

        with transaction.atomic():
            # Create the payment record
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

            payment = TuitionPayment.objects.create(
                student=student,
                amount=amount,
                method=method,
                gcash_number=gcash_number or None,
                reference_no=reference_no or None,
                remarks=description or None,
            )

            # Update student's tuition balance (reduce by payment amount)
            student.tuition_balance = max(
                Decimal("0"), student.tuition_balance - amount
            )
            student.save()

        # Return response with payment details for receipt
        return Response(
            {
                "id": payment.id,
                "student_id": student.id,
                "student_name": f"{student.first_name} {student.last_name}",
                "amount": float(amount),
                "method": method,
                "payment_method": payment_method,
                "gcash_number": gcash_number,
                "gcash_reference": gcash_reference,
                "check_number": check_number,
                "reference_no": reference_no,
                "remarks": description,
                "previous_balance": previous_balance,
                "remaining_balance": float(student.tuition_balance),
                "created_at": payment.created_at.isoformat(),
                "date": payment.date.isoformat(),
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


# ============== GRADUATION VIEWSETS ==============


class GraduationEventViewSet(viewsets.ModelViewSet):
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

        return queryset.order_by("-event_date")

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


class StudentGraduationViewSet(viewsets.ModelViewSet):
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

        return queryset.order_by("-registration_date")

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


class GraduationPaymentViewSet(viewsets.ModelViewSet):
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
        except:
            return Response(
                {"error": "Invalid amount"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            student_graduation = StudentGraduation.objects.get(id=student_graduation_id)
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
                    "error": f"Amount cannot exceed balance of ₱{student_graduation.balance}"
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            payment = GraduationPayment.objects.create(
                student_graduation=student_graduation,
                graduation_event=student_graduation.graduation_event,
                student=student_graduation.student,
                amount=amount,
                method=method,
                reference_number=reference_number,
                gcash_number=gcash_number,
                remarks=remarks,
                received_by=request.user.username,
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


# ============== ASSESSMENT VIEWSETS ==============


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


class StudentAssessmentViewSet(viewsets.ModelViewSet):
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


class AssessmentPaymentViewSet(viewsets.ModelViewSet):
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
        except StudentAssessment.DoesNotExist:
            return Response(
                {"error": "Assessment not found"}, status=status.HTTP_404_NOT_FOUND
            )
        except:
            return Response(
                {"error": "Invalid amount"}, status=status.HTTP_400_BAD_REQUEST
            )

        # Store previous balance before payment
        previous_balance = float(assessment.balance)

        payment = AssessmentPayment.objects.create(
            assessment=assessment,
            student=assessment.student,
            assessment_type=assessment.assessment_type,
            amount=amount,
            payment_method=request.data.get("payment_method", "Cash"),
            reference_number=request.data.get("reference_number", ""),
            gcash_number=request.data.get("gcash_number", ""),
            received_by=request.data.get("received_by", request.user.username),
            remarks=request.data.get("remarks", ""),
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


# ============== TOUR VIEWSETS ==============


class EducationalTourViewSet(viewsets.ModelViewSet):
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


class TourEnrollmentViewSet(viewsets.ModelViewSet):
    """Tour enrollment management"""

    queryset = TourEnrollment.objects.all().order_by("-enrollment_date")
    serializer_class = TourEnrollmentSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        """Enroll a student in a tour"""
        tour_id = request.data.get("tour_id")
        student_id = request.data.get("student_id")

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


class TourPaymentViewSet(viewsets.ModelViewSet):
    """Tour payment management"""

    queryset = TourPayment.objects.all().order_by("-payment_date")
    serializer_class = TourPaymentSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        """Create tour payment"""
        enrollment_id = request.data.get("enrollment_id")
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
                        "error": f"Payment amount (₱{amount:.2f}) exceeds remaining balance (₱{enrollment.balance:.2f})"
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
        except:
            return Response(
                {"error": "Invalid amount"}, status=status.HTTP_400_BAD_REQUEST
            )

        payment = TourPayment.objects.create(
            enrollment=enrollment,
            tour=enrollment.tour,
            student=enrollment.student,
            amount=amount,
            method=request.data.get("method", "Cash"),
            reference_number=request.data.get("reference_number", ""),
            received_by=request.data.get("received_by", request.user.username),
            remarks=request.data.get("remarks", ""),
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


# ============== REVENUE VIEWSET ==============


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

        # Get POS payments with sale items (only completed, and only those with actual sales)
        pos_payments = (
            Payment.objects.filter(status="completed", sale__isnull=False)
            .select_related("sale", "sale__student")
            .prefetch_related("sale__items__product")
        )

        # Get tuition payments
        tuition_payments = TuitionPayment.objects.all().select_related("student")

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
        general_payments = Payment.objects.filter(
            Q(payment_type__in=['Miscellaneous', 'Laboratory', 'Assessment', 'Other'])
            | Q(is_walk_in=True, sale__isnull=True)
        ).select_related("student")

        # Filter POS payments (only those with a sale - actual POS transactions)
        if revenue_type == "" or revenue_type == "pos":
            if search_query:
                pos_payments = pos_payments.filter(
                    Q(sale__customer_name__icontains=search_query)
                    | Q(sale__student__first_name__icontains=search_query)
                    | Q(sale__student__last_name__icontains=search_query)
                    | Q(sale__student__lrn__icontains=search_query)
                )
            if payment_method:
                pos_payments = pos_payments.filter(payment_method=payment_method)
            if date_from:
                pos_payments = pos_payments.filter(created_at__date__gte=date_from)
            if date_to:
                pos_payments = pos_payments.filter(created_at__date__lte=date_to)

            for payment in pos_payments:
                customer = ""
                if payment.sale.student:
                    customer = f"{payment.sale.student.first_name} {payment.sale.student.last_name}"
                elif payment.sale.customer_name:
                    customer = payment.sale.customer_name
                else:
                    customer = "Walk-in Customer"

                # Get product details
                products_list = []
                for item in payment.sale.items.all():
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
                        }
                    )

                revenue_list.append(
                    {
                        "id": payment.id,
                        "type": "POS",
                        "date": payment.created_at.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.payment_method,
                        "reference": payment.reference_number or "-",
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
                        "type": "Tuition",
                        "date": payment.date.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.method,
                        "reference": payment.reference_no or "-",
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
                        "type": "Assessment",
                        "date": payment.payment_date.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.payment_method,
                        "reference": payment.reference_number or "-",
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
                        "type": "Tour",
                        "date": payment.payment_date.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.method,
                        "reference": payment.reference_number or "-",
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
                        "type": "Graduation",
                        "date": payment.payment_date.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.method,
                        "reference": payment.reference_number or "-",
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
                        "type": payment.payment_type or "General",
                        "date": payment.created_at.isoformat(),
                        "customer": customer,
                        "amount": float(payment.amount),
                        "method": payment.payment_method,
                        "reference": payment.reference_number or "-",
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

        # Calculate totals
        total_pos = Payment.objects.filter(status="completed", sale__isnull=False).aggregate(Sum("amount"))["amount__sum"] or 0
        total_tuition = (
            TuitionPayment.objects.aggregate(Sum("amount"))["amount__sum"] or 0
        )
        total_assessment = (
            AssessmentPayment.objects.aggregate(Sum("amount"))["amount__sum"] or 0
        )
        total_dorm = DormPayment.objects.aggregate(Sum("amount"))["amount__sum"] or 0
        total_tour = TourPayment.objects.aggregate(Sum("amount"))["amount__sum"] or 0
        total_graduation = (
            GraduationPayment.objects.aggregate(Sum("amount"))["amount__sum"] or 0
        )
        total_general = (
            Payment.objects.filter(
                Q(payment_type__in=['Miscellaneous', 'Laboratory', 'Assessment', 'Other'])
                | Q(is_walk_in=True, sale__isnull=True)
            ).aggregate(Sum("amount"))["amount__sum"] or 0
        )
        total_revenue = (
            total_pos
            + total_tuition
            + total_assessment
            + total_dorm
            + total_tour
            + total_graduation
            + total_general
        )

        # Count transactions
        pos_count = Payment.objects.filter(status="completed", sale__isnull=False).count()
        tuition_count = TuitionPayment.objects.count()
        assessment_count = AssessmentPayment.objects.count()
        dorm_count = DormPayment.objects.count()
        tour_count = TourPayment.objects.count()
        graduation_count = GraduationPayment.objects.count()
        general_count = Payment.objects.filter(
            Q(payment_type__in=['Miscellaneous', 'Laboratory', 'Assessment', 'Other'])
            | Q(is_walk_in=True, sale__isnull=True)
        ).count()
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
                "revenue": revenue_list,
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

    @action(detail=False, methods=["get"])
    def report(self, request):
        """Generate revenue report"""
        from django.utils import timezone
        from datetime import timedelta

        date_from = request.query_params.get("date_from", "")
        date_to = request.query_params.get("date_to", "")
        report_type = request.query_params.get("type", "all")

        # Parse dates and set defaults
        if date_from:
            start_date = datetime.strptime(date_from, "%Y-%m-%d").date()
        else:
            today = timezone.now().date()
            start_date = today.replace(day=1)
            date_from = start_date.strftime("%Y-%m-%d")

        if date_to:
            end_date = datetime.strptime(date_to, "%Y-%m-%d").date()
            end_date = end_date + timedelta(days=1)
        else:
            end_date = timezone.now().date() + timedelta(days=1)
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
                    created_at__date__gte=start_date, created_at__date__lt=end_date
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
                        "amount": float(sale.total),
                        "method": payment_method,
                        "reference": "-",
                        "products": products_list,
                    }
                )

            pos_sales_total = (
                pos_sales_query.aggregate(total=Sum("total"))["total"] or 0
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
                        "reference": payment.reference_no or "-",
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
                        "reference": payment.reference_number or "-",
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
                        "reference": payment.reference_number or "-",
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
                        "reference": payment.reference_number or "-",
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
                    Q(payment_type__in=['Miscellaneous', 'Laboratory', 'Assessment', 'Other'])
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
                        "reference": payment.reference_number or "-",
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


class PaymentViewSet(viewsets.ModelViewSet):
    """Payment CRUD for Miscellaneous/Laboratory/Assessment/Other (non-tuition) payments"""

    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = Payment.objects.all().order_by("-created_at")
        status_filter = self.request.query_params.get("status")
        search = self.request.query_params.get("search", "")
        payment_type = self.request.query_params.get("payment_type")

        if status_filter:
            queryset = queryset.filter(status=status_filter)

        if payment_type:
            queryset = queryset.filter(payment_type=payment_type)

        if search:
            queryset = queryset.filter(
                Q(payer_name__icontains=search)
                | Q(reference_number__icontains=search)
                | Q(student__first_name__icontains=search)
                | Q(student__last_name__icontains=search)
            )

        return queryset

    def get_serializer_class(self):
        from .serializers import PaymentSerializer
        return PaymentSerializer
