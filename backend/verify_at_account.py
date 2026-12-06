#!/usr/bin/env python3
"""
Quick check: Africa's Talking sandbox SMS via the official SDK.

Setup:
  pip install -r requirements/base.txt    # includes africastalking

Credentials (do not hardcode secrets in this file):
  export AFRICASTALKING_API_KEY="your_sandbox_key"
  # optional, defaults to sandbox user for sandbox:
  # export AFRICASTALKING_USERNAME="sandbox"
"""
import os
import sys
from pathlib import Path

try:
    import africastalking
except ImportError:
    print("Error: the 'africastalking' package is not installed for this Python.")
    print("Python in use: %s" % sys.executable)
    print("Install into the *same* interpreter (avoids pip/python mismatch):")
    print("  python -m pip install -r requirements/base.txt")
    print("  # or:  python -m pip install africastalking==2.0.2")
    print("If you use the dev stack:  python -m pip install -r requirements/development.txt")
    sys.exit(1)

# Env wins over file. Then load backend/.env if present (same as Django).
_backend_dir = Path(__file__).resolve().parent
_env_path = _backend_dir / ".env"
if _env_path.is_file():
    from decouple import Config, RepositoryEnv

    _dec = Config(RepositoryEnv(_env_path))
    api_key = (os.environ.get("AFRICASTALKING_API_KEY") or _dec("AFRICASTALKING_API_KEY", default="")).strip()
    username = (
        os.environ.get("AFRICASTALKING_USERNAME")
        or _dec("AFRICASTALKING_USERNAME", default="sandbox")
    ).strip()
else:
    api_key = (os.environ.get("AFRICASTALKING_API_KEY") or "").strip()
    username = (os.environ.get("AFRICASTALKING_USERNAME") or "sandbox").strip()

if not api_key:
    print("Set AFRICASTALKING_API_KEY to your sandbox API key from account.africastalking.com (Sandbox app).")
    print("Either:")
    print("  • Add a line to %s" % _env_path)
    print("      AFRICASTALKING_API_KEY=atsk_...")
    print("  • Or:  export AFRICASTALKING_API_KEY='atsk_...'")
    sys.exit(1)

recipients = [os.environ.get("AT_TEST_RECIPIENT", "+260971234567")]
message = os.environ.get(
    "AT_TEST_MESSAGE",
    "Hello from Ulimi Connect — Africa's Talking sandbox test.",
)

print("Connecting to Africa's Talking (sandbox username=%r)..." % (username,))

africastalking.initialize(username, api_key)
sms = africastalking.SMS

print("Sending test SMS to %r..." % (recipients[0],))
try:
    response = sms.send(message, recipients)
    print("Response:")
    print(response)
except Exception as e:
    print("Error sending SMS: %s" % e)
    raise
