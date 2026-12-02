from datetime import datetime, timezone
from typing import Optional


class CommunicationPreferences:
    def __init__(
        self,
        sms_enabled: bool = True,
        email_enabled: bool = True,
        voice_enabled: bool = False,
        push_enabled: bool = False,
        quiet_hours_start: Optional[str] = None,
        quiet_hours_end: Optional[str] = None,
        opt_out_timestamp: Optional[datetime] = None
    ):
        self.sms_enabled = sms_enabled
        self.email_enabled = email_enabled
        self.voice_enabled = voice_enabled
        self.push_enabled = push_enabled
        self.quiet_hours_start = quiet_hours_start
        self.quiet_hours_end = quiet_hours_end

        # Domain Invariant: Opt-out timestamp synchronization
        if not self.sms_enabled and not self.email_enabled:
            self.opt_out_timestamp = opt_out_timestamp or datetime.now(timezone.utc)
        else:
            self.opt_out_timestamp = None

    def is_fully_opted_out(self) -> bool:
        return not self.sms_enabled and not self.email_enabled

    def with_updated_channels(
        self,
        sms: Optional[bool] = None,
        email: Optional[bool] = None,
        voice: Optional[bool] = None,
        push: Optional[bool] = None
    ) -> "CommunicationPreferences":
        return CommunicationPreferences(
            sms_enabled=sms if sms is not None else self.sms_enabled,
            email_enabled=email if email is not None else self.email_enabled,
            voice_enabled=voice if voice is not None else self.voice_enabled,
            push_enabled=push if push is not None else self.push_enabled,
            quiet_hours_start=self.quiet_hours_start,
            quiet_hours_end=self.quiet_hours_end,
            opt_out_timestamp=self.opt_out_timestamp
        )
