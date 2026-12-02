import re


class EmailAddress:
    EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

    def __init__(self, email: str):
        if not email or not isinstance(email, str):
            raise ValueError("Email address cannot be empty.")
        normalized = email.strip().lower()
        if not self.EMAIL_REGEX.match(normalized):
            raise ValueError(f"Invalid email address format: '{email}'")
        self.value = normalized

    def equals(self, other: object) -> bool:
        if not isinstance(other, EmailAddress):
            return False
        return self.value == other.value

    def __eq__(self, other: object) -> bool:
        return self.equals(other)

    def __str__(self) -> str:
        return self.value

    def __repr__(self) -> str:
        return f"EmailAddress('{self.value}')"
