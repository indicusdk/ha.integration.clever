"""Constants for the (unofficial) Clever integration."""

from datetime import timedelta

DOMAIN = "clever"

# Clever app 26.46.0 (Android)
APP_VERSION = "26.46.0"
BASE_URL = "https://mobileapp-backend.clever.dk/api/v6/"
API_KEY_HEADER = "Basic bW9iaWxlYXBwOmFwaWtleQ=="

# Firebase project used by the app (public client config from the app's resources)
FIREBASE_API_KEY = "AIzaSyAQpjnGi6Tvk_sO9JFdS5Hj2NBuIEIAZjo"
FIREBASE_PROJECT = "clever-app-prod"
FIRESTORE_DB = "user-database"

# Clever Android app identity, used to satisfy the Firebase API key's app restriction.
ANDROID_PACKAGE = "dk.clever.app"
ANDROID_CERT_SHA1 = "2B187B6CBA980988B235ED26BF755FEE7C1E0A43"

CONF_EMAIL = "email"
CONF_PASSWORD = "password"
CONF_REFRESH_TOKEN = "refresh_token"
CONF_UID = "uid"
CONF_BOX_ID = "box_id"
CONF_CONNECTOR_ID = "connector_id"

SCAN_INTERVAL = timedelta(seconds=15)  # live session (Firestore); slow data still every 30 min
SLOW_INTERVAL = timedelta(minutes=30)  # installations, history, energitillæg, profiles
TIMED_BOOST_MINUTES = 30
