from pydantic import BaseModel, Field, field_validator
from typing import List, Optional
from datetime import date
from decimal import Decimal


class LineItem(BaseModel):
    description: str = Field(description="Description of the item or service")
    quantity: int = Field(description="Quantity of items")
    unit_price: Decimal = Field(description="Price per unit")
    total_price: Decimal = Field(description="Total price for this line")

    @field_validator("unit_price", "total_price", mode="before")
    @classmethod
    def parse_decimal(cls, v):
        if isinstance(v, str):
            return Decimal(v.replace("$", "").replace(",", "").strip())
        return v


class InvoiceSchema(BaseModel):
    invoice_number: str = Field(description="Unique invoice identifier")
    vendor_name: str = Field(description="Company issuing the invoice")
    vendor_address: Optional[str] = Field(default=None, description="Vendor address")
    invoice_date: date = Field(description="Date the invoice was issued")
    due_date: Optional[date] = Field(default=None, description="Payment due date")
    customer_name: str = Field(description="Customer or client name")
    customer_address: Optional[str] = Field(default=None, description="Customer address")
    line_items: List[LineItem] = Field(description="List of billed items")
    subtotal: Decimal = Field(description="Sum before tax")
    tax_amount: Optional[Decimal] = Field(default=None, description="Total tax")
    total_amount: Decimal = Field(description="Total amount due")
    currency: str = Field(default="USD", description="Currency code")
    payment_terms: Optional[str] = Field(default=None, description="e.g., Net 30")
    notes: Optional[str] = Field(default=None, description="Additional notes")

    @field_validator("subtotal", "tax_amount", "total_amount", mode="before")
    @classmethod
    def parse_money(cls, v):
        if isinstance(v, str):
            return Decimal(v.replace("$", "").replace(",", "").strip())
        return v
