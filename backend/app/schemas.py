from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class SkuCreate(BaseModel):
    sku_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    unit: str = Field(default="ea", min_length=1, max_length=16)
    barcode: str | None = Field(default=None, max_length=64)
    active: bool = True

    @field_validator("sku_code", "name", "unit")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be blank")
        return cleaned

    @field_validator("barcode")
    @classmethod
    def strip_barcode(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class SkuUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    unit: str | None = Field(default=None, min_length=1, max_length=16)
    barcode: str | None = Field(default=None, max_length=64)
    active: bool | None = None


class SkuOut(BaseModel):
    id: int
    sku_code: str
    name: str
    description: str
    unit: str
    barcode: str | None
    active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class LocationCreate(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    zone: str = Field(min_length=1, max_length=32)
    aisle: str | None = Field(default=None, max_length=16)
    bin: str | None = Field(default=None, max_length=16)
    location_type: Literal["receiving", "storage", "pick", "shipping", "quarantine"]
    active: bool = True

    @field_validator("code", "name", "zone")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip().upper() if value else value
        if not cleaned:
            raise ValueError("must not be blank")
        return cleaned


class LocationOut(BaseModel):
    id: int
    code: str
    name: str
    zone: str
    aisle: str | None
    bin: str | None
    location_type: str
    active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class BalanceOut(BaseModel):
    sku_id: int
    sku_code: str
    sku_name: str
    unit: str
    location_id: int
    location_code: str
    zone: str
    location_type: str
    on_hand: int
    reserved: int
    available: int
    updated_at: datetime


class MovementOut(BaseModel):
    id: int
    occurred_at: datetime
    movement_type: str
    sku_id: int
    sku_code: str
    from_location_id: int | None
    from_location_code: str | None
    to_location_id: int | None
    to_location_code: str | None
    quantity: int
    reason_code: str | None
    reference_type: str | None
    reference_id: int | None
    idempotency_key: str | None
    actor: str
    notes: str


class ShipmentLineIn(BaseModel):
    sku_id: int
    quantity: int = Field(gt=0)


class ShipmentCreate(BaseModel):
    shipment_number: str = Field(min_length=1, max_length=32)
    direction: Literal["inbound", "outbound"]
    partner_name: str = Field(min_length=1, max_length=160)
    expected_at: datetime | None = None
    notes: str = ""
    lines: list[ShipmentLineIn] = Field(min_length=1)


class ShipmentLineOut(BaseModel):
    id: int
    sku_id: int
    sku_code: str
    sku_name: str
    unit: str
    quantity: int
    quantity_processed: int
    quantity_remaining: int


class ShipmentOut(BaseModel):
    id: int
    shipment_number: str
    direction: str
    status: str
    partner_name: str
    expected_at: datetime | None
    notes: str
    created_at: datetime
    updated_at: datetime
    lines: list[ShipmentLineOut]


class ReorderRuleIn(BaseModel):
    sku_id: int
    min_qty: int = Field(ge=0)
    reorder_qty: int = Field(gt=0)
    target_qty: int | None = Field(default=None, ge=0)
    active: bool = True


class ReorderRuleOut(BaseModel):
    id: int
    sku_id: int
    sku_code: str
    sku_name: str
    unit: str
    min_qty: int
    reorder_qty: int
    target_qty: int | None
    active: bool
    available_qty: int
    on_hand_qty: int
    reserved_qty: int
    below_threshold: bool
    suggested_qty: int


class NotificationOut(BaseModel):
    id: int
    kind: str
    sku_id: int
    sku_code: str
    sku_name: str
    severity: str
    title: str
    body: str
    available_qty: int
    threshold_qty: int
    suggested_qty: int
    created_at: datetime
    acknowledged_at: datetime | None
    resolved_at: datetime | None


class CommandBase(BaseModel):
    actor: str = Field(default="operator", min_length=1, max_length=80)
    notes: str = ""
    occurred_at: datetime | None = None


class ReceiveCommand(CommandBase):
    sku_id: int
    location_id: int
    quantity: int = Field(gt=0)
    shipment_id: int | None = None
    shipment_line_id: int | None = None


class MoveCommand(CommandBase):
    sku_id: int
    from_location_id: int
    to_location_id: int
    quantity: int = Field(gt=0)
    movement_type: Literal["MOVE", "PUTAWAY"] = "MOVE"


class ReserveCommand(CommandBase):
    sku_id: int
    location_id: int
    quantity: int = Field(gt=0)
    shipment_line_id: int | None = None


class ReleaseCommand(CommandBase):
    reservation_id: int


class PickCommand(CommandBase):
    sku_id: int
    from_location_id: int
    to_location_id: int
    quantity: int = Field(gt=0)
    reservation_id: int | None = None
    shipment_line_id: int | None = None


class ShipCommand(CommandBase):
    sku_id: int
    location_id: int
    quantity: int = Field(gt=0)
    shipment_id: int | None = None
    shipment_line_id: int | None = None


class AdjustCommand(CommandBase):
    sku_id: int
    location_id: int
    counted_qty: int = Field(ge=0)
    reason_code: Literal["CYCLE_COUNT", "DAMAGE", "FOUND", "SHRINK", "DATA_CORRECTION"]


class CommandResult(BaseModel):
    movement: MovementOut
    balances: list[BalanceOut]
    replayed: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)


class ScanLookupOut(BaseModel):
    query: str
    match_type: Literal["sku", "barcode", "location", "none"]
    sku: SkuOut | None = None
    location: LocationOut | None = None
    balances: list[BalanceOut] = Field(default_factory=list)


class HealthOut(BaseModel):
    status: str
    warehouse: str
    timezone: str
    database: str
