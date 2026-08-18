import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.gis",
    "rest_framework",
    "rest_framework_gis",
    "corsheaders",
    "core",
    "api",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "flood_pipeline.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "flood_pipeline.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": os.environ.get("DB_NAME", "flood_pipeline"),
        "USER": os.environ.get("DB_USER", "postgres"),
        "PASSWORD": os.environ.get("DB_PASSWORD", "postgres"),
        "HOST": os.environ.get("DB_HOST", "localhost"),
        "PORT": os.environ.get("DB_PORT", "5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
}

CORS_ALLOW_ALL_ORIGINS = True

MODEL_WEIGHTS = {
    "unet_s1": os.environ.get("UNET_WEIGHTS_PATH", str(BASE_DIR / "media/models/unet_s1.pth")),
    "prithvi_s2": os.environ.get("PRITHVI_WEIGHTS_PATH", str(BASE_DIR / "media/models/prithvi_s2.pth")),
}

MODEL_FUSION_WEIGHTS = {
    "w1": float(os.environ.get("FUSION_W1", "0.5")),
    "w2": float(os.environ.get("FUSION_W2", "0.5")),
}

FLOOD_MASK_THRESHOLD = float(os.environ.get("FLOOD_MASK_THRESHOLD", "0.5"))
ROAD_CLOSE_FLOOD_FRACTION = float(os.environ.get("ROAD_CLOSE_FLOOD_FRACTION", "0.3"))

GHSL_RASTER_PATH = os.environ.get("GHSL_RASTER_PATH", str(BASE_DIR / "media/data/ghsl_pop_2025.tif"))
MERIT_HAND_PATH = os.environ.get("MERIT_HAND_PATH", str(BASE_DIR / "media/data/merit_hand.tif"))
COPERNICUS_DEM_PATH = os.environ.get("COPERNICUS_DEM_PATH", str(BASE_DIR / "media/data/copernicus_dem.tif"))

DEMAND_POLICY_VERSION = os.environ.get("DEMAND_POLICY_VERSION", "v1.0")
DEMAND_RATES = {
    "food_kg_per_person_per_day": 0.5,
    "water_litre_per_person_per_day": 3.0,
    "medical_kits_per_1000": 2.0,
    "life_jackets_per_100": 5.0,
    "boats_per_1000": 1.0,
}

PRIORITY_WEIGHTS = {
    "affected_population": 0.25,
    "population_density": 0.10,
    "flood_severity": 0.20,
    "expansion_rate": 0.15,
    "isolation": 0.20,
    "road_inaccessibility": 0.10,
}

PRIORITY_THRESHOLDS = {
    "LOW": 0.25,
    "MODERATE": 0.5,
    "HIGH": 0.75,
}

# Mean depth (meters) treated as "worst case" when normalizing depth into
# the 0-1 severity score used by priority weighting. Tune per-region if
# you have local flood-damage/depth calibration data.
SEVERITY_DEPTH_REFERENCE_M = float(os.environ.get("SEVERITY_DEPTH_REFERENCE_M", "3.0"))

# How far (meters) around a cluster counts as "nearby roads" when scoring
# road_inaccessibility.
ACCESSIBILITY_BUFFER_M = float(os.environ.get("ACCESSIBILITY_BUFFER_M", "2000"))
