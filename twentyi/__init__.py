"""
twentyi — Framework-agnostic Python SDK and Intercom HMAC Gatekeeper utilities
for the 20i Reseller Hosting API.
"""

from .client import TwentyIClient
from .exceptions import (
    IntercomBridgeError,
    TwentyIAuthError,
    TwentyIError,
    TwentyINotFoundError,
    TwentyIRateLimitError,
    TwentyIUpstreamError,
)
from .intercom import IntercomBridge
from .models import (
    HostingPackage,
    IntercomTicket,
    OTPVerificationResult,
    ResellerAccount,
    StackUser,
)
from .security import (
    OTPChallenge,
    compute_intercom_user_hash,
    encode_general_api_key,
    generate_otp,
    normalize_bearer_token,
    verify_intercom_user_hash,
)

__version__ = "0.2.0"

__all__ = [
    "__version__",
    "HostingPackage",
    "IntercomBridge",
    "IntercomBridgeError",
    "IntercomTicket",
    "OTPChallenge",
    "OTPVerificationResult",
    "ResellerAccount",
    "StackUser",
    "TwentyIAuthError",
    "TwentyIClient",
    "TwentyIError",
    "TwentyINotFoundError",
    "TwentyIRateLimitError",
    "TwentyIUpstreamError",
    "compute_intercom_user_hash",
    "encode_general_api_key",
    "generate_otp",
    "normalize_bearer_token",
    "verify_intercom_user_hash",
]
