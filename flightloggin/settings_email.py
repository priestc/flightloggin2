from .settings_private import *

EMAIL_USE_TLS = True
EMAIL_HOST = 'email-smtp.us-east-1.amazonaws.com'
EMAIL_HOST_PASSWORD = SMTP_PASSWORD
EMAIL_HOST_USER = SMTP_USERNAME
DEFAULT_FROM_EMAIL = 'info@flightlogg.in'