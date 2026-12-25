from pydantic import BaseModel, Field

from didban.company.service import TaxUnitInput


class TaxUnitFields(BaseModel):
    tax_branch_code: str = Field(max_length=20)
    postal_code: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=500)

    def to_input(self) -> TaxUnitInput:
        return TaxUnitInput(self.tax_branch_code, self.postal_code, self.address)


class TaxUnitRequest(TaxUnitFields):
    version: int = Field(ge=0)
