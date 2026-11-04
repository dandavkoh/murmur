import os

# Must be set before app.main is imported (it builds the app at import time).
os.environ.update(
    SESSION_SECRET="test-secret-test-secret-test-secret-1234",
    AUTH_MODE="dev",
    DEV_USERS="alice:alice",
)
