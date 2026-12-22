"""Test-wide environment: no background scheduler, mock CRM, nothing sent anywhere.

Settings are read when app.config is first imported, so these must be set
before any test module imports the app.
"""

import os

os.environ.setdefault("FOLLOWUP_SCHEDULER_ENABLED", "false")
os.environ.setdefault("KIPPS_CRM_MODE", "mock")
os.environ.setdefault("KIPPS_API_KEY", "")
os.environ.setdefault("KIPPS_SEND_ALLOWLIST", "")
os.environ.setdefault("RAZORPAY_MOCK_MODE", "true")
os.environ.setdefault("MOCK_COURIER_MODE", "true")
os.environ.setdefault("KIPPS_TOOL_SHARED_SECRET", "")
