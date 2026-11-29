from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.data_classification import DataClassification
from app.schemas.incident import require_nonempty


class ResourceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    resource_type: str = Field(min_length=1, max_length=100)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    capacity: int = Field(gt=0)
    availability: bool = True
    capability: str = Field(min_length=1, max_length=255)

    @field_validator("name", "resource_type", "capability")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        return require_nonempty(value)


class ResourceAvailabilityUpdate(BaseModel):
    availability: bool


class ResourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    resource_type: str
    latitude: float
    longitude: float
    capacity: int
    availability: bool
    capability: str
    data_classification: DataClassification = DataClassification.UNKNOWN
