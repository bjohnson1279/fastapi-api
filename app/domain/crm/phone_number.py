import re


class PhoneNumber:
    def __init__(self, phone: str):
        if not phone or not isinstance(phone, str):
            raise ValueError("Phone number cannot be empty.")
        cleaned = re.sub(r"(?!^\+)[^\d]", "", phone.strip())
        digits = re.sub(r"\D", "", cleaned)
        if len(digits) < 10:
            raise ValueError(f"Invalid phone number: must contain at least 10 digits. Received: '{phone}'")
        self.value = cleaned

    def equals(self, other: object) -> bool:
        if not isinstance(other, PhoneNumber):
            return False
        return self.value == other.value

    def __eq__(self, other: object) -> bool:
        return self.equals(other)

    def __str__(self) -> str:
        return self.value

    def __repr__(self) -> str:
        return f"PhoneNumber('{self.value}')"
