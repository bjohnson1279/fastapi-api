class Address:
    def __init__(
        self,
        street: str,
        city: str = "",
        state: str = "",
        zip_code: str = "",
        country: str = "US"
    ):
        if not street or not isinstance(street, str) or not street.strip():
            raise ValueError("Street address cannot be empty.")
        self.street = street.strip()
        self.city = city.strip()
        self.state = state.strip()
        self.zip_code = zip_code.strip()
        self.country = country.strip().upper()

    @property
    def full_address(self) -> str:
        parts = [self.street]
        if self.city:
            parts.append(self.city)
        if self.state and self.zip_code:
            parts.append(f"{self.state} {self.zip_code}")
        elif self.state:
            parts.append(self.state)
        elif self.zip_code:
            parts.append(self.zip_code)
        return ", ".join(parts)

    def equals(self, other: object) -> bool:
        if not isinstance(other, Address):
            return False
        return (
            self.street.lower() == other.street.lower()
            and self.city.lower() == other.city.lower()
            and self.state.lower() == other.state.lower()
            and self.zip_code == other.zip_code
            and self.country == other.country
        )

    def __eq__(self, other: object) -> bool:
        return self.equals(other)

    def __str__(self) -> str:
        return self.full_address
