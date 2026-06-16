from django.contrib import admin
from django.urls import path, include
from django.conf.urls.static import static
from django.conf import settings
from django.shortcuts import redirect


def root_redirect(request):
    """
    Root URL redirect based on user authentication status.
    """
    # Check authentication first
    if not request.user.is_authenticated:
        return redirect('staff:staff_login')
    
    # Check user type
    if request.user.is_superuser:
        return redirect('admin:index')
    elif request.user.is_staff:
        return redirect('staff:staff_dashboard')
    
    # Default to login
    return redirect('staff:staff_login')


urlpatterns = [
    # Root redirect - MUST BE FIRST
    path('', root_redirect, name='home'),
    
    # Admin panel
    path("admin/", admin.site.urls),
    
    # Staff app - includes all staff URLs (login, dashboard, etc.)
    path("staff/", include("staff.urls")),
    
    #api's
    path('api/', include('api.urls')),
    path('api/', include('school_config.urls')),  # School configuration API
    path('api-auth/', include('rest_framework.urls')),  # Add this for browsable API

    # Other apps
    path("students/", include("students.urls")),
    path("products/", include("products.urls")),
    path("sales/", include("sales.urls")),
    path("revenue/", include("revenue.urls")),
    path("payments/", include("payments.urls")),
    path("cashier/", include("cashier.urls")),
    path("dorm/", include("dorm.urls")),
    path("tours/", include("tours.urls")),
    path("assessment/", include("assessment.urls")),
    path("graduation/", include("graduation.urls")),
]

# Serve static and media files in development)
if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])
    # Serve media files (uploads like student documents, photos, etc.)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)