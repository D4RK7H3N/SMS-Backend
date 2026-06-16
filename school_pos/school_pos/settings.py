import os
import socket
from pathlib import Path

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# ============================================================================
# AUTO-DETECT LOCAL IP ADDRESS
# ============================================================================
def get_local_ip():
    """Auto-detect local IP address for LAN deployment."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(1)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv(
    "SECRET_KEY", "django-insecure-^4oe2d!y*7^$wm6a!(u48x=g^6%0ec76j8gd4rpe)1u3cc)g_5"
)

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.getenv("DEBUG", "True").lower() in ["true", "1", "yes"]

# ============================================================================
# ALLOWED HOSTS FOR LAN DEPLOYMENT
# ============================================================================
# Auto-detect IP or use environment variable
DETECTED_IP = os.getenv("SERVER_IP", get_local_ip())
SERVER_IP = DETECTED_IP

# Get subnet for ALLOWED_HOSTS (e.g., 192.168.1 from 192.168.1.100)
ip_parts = SERVER_IP.split(".")
SUBNET = (
    f"{ip_parts[0]}.{ip_parts[1]}.{ip_parts[2]}" if len(ip_parts) == 4 else "192.168.1"
)

ALLOWED_HOSTS = [
    SERVER_IP,  # Your server's IP address
    "localhost",  # For local testing
    "127.0.0.1",  # Loopback address
    f"{SUBNET}.*",  # Allow all IPs in your subnet
    "*",  # Allow all hosts (for LAN deployment only)
    ".ngrok-free.dev", # Allow ngrok subdomains for testing
]

# ============================================================================
# JAZZMIN ADMIN THEME
# ============================================================================
JAZZMIN_SETTINGS = {
    "site_title": "School Admin",
    "site_header": "School Management System",
    "site_brand": "SMS",
    "welcome_sign": "Welcome to School Management System",
    "copyright": "School Management System",
    "site_logo": None,
    "login_logo": None,
    "site_logo_classes": "img-circle",
    "custom_css": "css/admin_custom.css",
    "topmenu_links": [
        {"name": "Home", "url": "admin:index", "permissions": ["auth.view_user"]},
        {"name": "View Site", "url": "/", "new_window": True},
    ],
    "show_sidebar": True,
    "navigation_expanded": True,
    "icons": {
        "auth": "fas fa-users-cog",
        "auth.user": "fas fa-user",
        "auth.Group": "fas fa-users",
        "students": "fas fa-user-graduate",
        "staff": "fas fa-chalkboard-teacher",
        "products": "fas fa-box",
        "sales": "fas fa-cash-register",
        "payments": "fas fa-credit-card",
        "cashier": "fas fa-money-bill-wave",
        "revenue": "fas fa-chart-line",
        "tuition": "fas fa-file-invoice-dollar",
        "tours": "fas fa-bus",
        "dorm": "fas fa-bed",
        "assessment": "fas fa-clipboard-check",
        "tracks": "fas fa-road",
        "graduation": "fas fa-graduation-cap",
        "school_config": "fas fa-cogs",
    },
    "default_icon_parents": "fas fa-folder",
    "default_icon_children": "fas fa-circle",
    "related_modal_active": True,
    "use_google_fonts_cdn": True,
    "changeform_format": "horizontal_tabs",
}

JAZZMIN_UI_TWEAKS = {
    "navbar_small_text": False,
    "footer_small_text": False,
    "body_small_text": False,
    "brand_small_text": False,
    "brand_colour": "navbar-dark",
    "accent": "accent-primary",
    "navbar": "navbar-dark navbar-primary",
    "no_navbar_border": False,
    "navbar_fixed": True,
    "layout_boxed": False,
    "footer_fixed": False,
    "sidebar_fixed": True,
    "sidebar": "sidebar-dark-primary",
    "sidebar_nav_small_text": False,
    "sidebar_disable_expand": False,
    "sidebar_nav_child_indent": True,
    "sidebar_nav_compact_style": False,
    "sidebar_nav_legacy_style": False,
    "sidebar_nav_flat_style": False,
    "theme": "darkly",
    "dark_mode_theme": "darkly",
    "button_classes": {
        "primary": "btn-primary",
        "secondary": "btn-secondary",
        "info": "btn-info",
        "warning": "btn-warning",
        "danger": "btn-danger",
        "success": "btn-success",
    },
}

# Application definition
INSTALLED_APPS = [
    "jazzmin",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "corsheaders",
    "api",
    "students",
    "staff",
    "products",
    "sales",
    "payments",
    "cashier",
    "revenue",
    "tuition",
    "tours",
    "dorm",
    "assessment",
    "tracks",
    "graduation",
    "school_config",
    "dropouts",
    "accounts",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "school_pos.middleware.StaffAuthenticationMiddleware",
]

ROOT_URLCONF = "school_pos.urls"

# Template Configuration
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            BASE_DIR / "templates",
            BASE_DIR / "staff" / "templates",
            BASE_DIR / "students" / "templates",
            BASE_DIR / "dorm" / "templates",
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "school_config.context_processors.school_config",
            ],
        },
    },
]

WSGI_APPLICATION = "school_pos.wsgi.application"

# ============================================================================
# DATABASE CONFIGURATION
# ============================================================================
import dj_database_url

# Default database configuration for local development
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DB_NAME", "SMSS"),
        "USER": os.getenv("DB_USER", "postgres"),
        "PASSWORD": os.getenv("DB_PASSWORD", "darkzhen"),
        "HOST": os.getenv("DB_HOST", "localhost"),
        "PORT": os.getenv("DB_PORT", "5432"),
    }
}

# Override with DATABASE_URL if provided (for Render deployment)
if os.getenv("DATABASE_URL"):
    DATABASES["default"] = dj_database_url.parse(
        os.getenv("DATABASE_URL"),
        conn_max_age=600,
        conn_health_checks=True,
    )

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Authentication Backends
AUTHENTICATION_BACKENDS = [
    "school_pos.authentication.CaseInsensitiveAuthBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# Login URL for Django admin (use admin's built-in login page)
LOGIN_URL = "/admin/login/"
LOGIN_REDIRECT_URL = "/admin/"

# Internationalization
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"

# Media files
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Default primary key field type
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ============================================================================
# REST FRAMEWORK CONFIGURATION
# ============================================================================
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
}

# ============================================================================
# CORS SETTINGS FOR LAN DEPLOYMENT
# ============================================================================
# Allow all origins for LAN deployment
CORS_ALLOW_ALL_ORIGINS = True

CORS_ALLOW_CREDENTIALS = True

# ============================================================================
# SESSION & COOKIE SETTINGS FOR LAN
# ============================================================================
SESSION_COOKIE_AGE = 86400
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_DOMAIN = None  # Allow cross-IP sessions
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = False  # Set to True if using HTTPS
SESSION_COOKIE_PATH = "/"

# ============================================================================
# CSRF SETTINGS FOR LAN
# ============================================================================
CSRF_COOKIE_DOMAIN = None
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = False  # Set to True if using HTTPS
CSRF_COOKIE_PATH = "/"
CSRF_COOKIE_HTTPONLY = False  # JavaScript needs to access it

CSRF_TRUSTED_ORIGINS = [
    f"http://{SERVER_IP}:8000",
    f"http://{SERVER_IP}:80",
    f"http://{SERVER_IP}:3000",
    "http://localhost",
    "http://localhost:8000",
    "http://127.0.0.1",
    "http://127.0.0.1:8000",
    'https://grafting-demote-cruelly.ngrok-free.dev',
]

# ============================================================================
# SECURITY SETTINGS (for LAN only)
# ============================================================================
# For production, set these to True and use HTTPS
SECURE_SSL_REDIRECT = False
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_SECURITY_POLICY = False  # Allow Electron app to load resources
X_FRAME_OPTIONS = "ALLOWALL"  # Allow framing (Electron uses embedded windows)

# ============================================================================
# LOGGING CONFIGURATION
# ============================================================================
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "{levelname} {asctime} {module} {process:d} {thread:d} {message}",
            "style": "{",
        },
        "simple": {
            "format": "{levelname} {asctime} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "simple",
        },
        "file": {
            "class": "logging.FileHandler",
            "filename": BASE_DIR / "logs" / "django.log",
            "formatter": "verbose",
        },
    },
    "root": {
        "handlers": ["console", "file"],
        "level": "INFO",
    },
    "loggers": {
        "django": {
            "handlers": ["console", "file"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

# Create logs directory if it doesn't exist
LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(exist_ok=True)
