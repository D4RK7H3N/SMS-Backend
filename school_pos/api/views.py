"""Viewset façade — implementations live in views_*.py modules."""
from .views_auth import LoginViewSet
from .views_students import StudentViewSet, StudentDocumentViewSet
from .views_dorm import DormBuildingViewSet, DormRoomViewSet, DormAssignmentViewSet, DormPaymentViewSet
from .views_sales import ProductViewSet, SaleViewSet, TerminalViewSet, DisbursementViewSet, CashReportViewSet, AdviserViewSet
from .views_tuition import TuitionPaymentViewSet
from .views_graduation import GraduationEventViewSet, StudentGraduationViewSet, GraduationPaymentViewSet
from .views_assessment import AssessmentTypeViewSet, StudentAssessmentViewSet, AssessmentPaymentViewSet
from .views_tours import EducationalTourViewSet, TourEnrollmentViewSet, TourPaymentViewSet
from .views_revenue import RevenueViewSet
from .views_payments import PaymentViewSet, StudentChargeViewSet

__all__ = ['AdviserViewSet', 'AssessmentPaymentViewSet', 'AssessmentTypeViewSet', 'CashReportViewSet', 'DisbursementViewSet', 'DormAssignmentViewSet', 'DormBuildingViewSet', 'DormPaymentViewSet', 'DormRoomViewSet', 'EducationalTourViewSet', 'GraduationEventViewSet', 'GraduationPaymentViewSet', 'LoginViewSet', 'PaymentViewSet', 'ProductViewSet', 'RevenueViewSet', 'SaleViewSet', 'StudentAssessmentViewSet', 'StudentChargeViewSet', 'StudentDocumentViewSet', 'StudentGraduationViewSet', 'StudentViewSet', 'TerminalViewSet', 'TourEnrollmentViewSet', 'TourPaymentViewSet', 'TuitionPaymentViewSet']
