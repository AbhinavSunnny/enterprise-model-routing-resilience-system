"""Validated machine-sensor request schema used by the inference services."""
from typing import Literal
from pydantic import BaseModel, Field


class PredictionInput(BaseModel):
    type: Literal["L", "M", "H"] = Field(..., description="Machine type")
    air_temperature: float = Field(..., ge=250, le=350)
    process_temperature: float = Field(..., ge=250, le=400)
    rotational_speed: float = Field(..., ge=0, le=10000)
    torque: float = Field(..., ge=0, le=200)
    tool_wear: float = Field(..., ge=0, le=300)
