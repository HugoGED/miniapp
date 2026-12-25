from decimal import Decimal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


class RetailEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    event_id: str = Field(min_length=1)
    event_time: AwareDatetime
    store_id: str = Field(min_length=1)
    sku: str = Field(min_length=1)
    quantity: int = Field(strict=True, gt=0, le=1_000_000)
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    currency: str = Field(pattern=r"^[A-Z]{3}$")

    # Pydantic would otherwise convert a float to Decimal without complaint.
    @field_validator("price", mode="before")
    @classmethod
    def reject_non_exact_price(cls, value: object) -> object:
        if not isinstance(value, (str, Decimal)):
            # Pydantic reports ValueError as a ValidationError; TypeError would escape.
            raise ValueError("price must be a string or Decimal")  # noqa: TRY004
        return value
