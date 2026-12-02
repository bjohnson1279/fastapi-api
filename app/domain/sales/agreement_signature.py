from datetime import datetime, timezone
from typing import Optional


class AgreementSignature:
    def __init__(
        self,
        signature_svg: str,
        signer_name: Optional[str] = None,
        signed_at: Optional[datetime] = None
    ):
        if not signature_svg or not isinstance(signature_svg, str) or not signature_svg.strip():
            raise ValueError("Signature data cannot be empty.")

        self.signature_svg = signature_svg.strip()
        self.signer_name = signer_name.strip() if signer_name else None
        self.signed_at = signed_at or datetime.now(timezone.utc)
