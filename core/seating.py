"""Rank seats using measured frequency responses on a shared logarithmic grid."""
from bisect import bisect_left
from math import log2, sqrt
from statistics import median
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/seating", tags=["seating"])
Point = tuple[float, float]

class Measurement(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    kind: Literal["corner", "seat"]
    points: list[Point] = Field(min_length=2, max_length=12000)

class Session(BaseModel):
    measurements: list[Measurement] = Field(min_length=1, max_length=24)
    minimum: float = Field(25, ge=20, le=120)
    maximum: float = Field(250, ge=100, le=500)

def interpolate(points, targets):
    by_frequency = {}
    for hz, level in points:
        if not 1 <= hz <= 100_000 or not -200 <= level <= 200:
            raise ValueError("Invalid frequency or level")
        by_frequency[hz] = level
    frequencies = sorted(by_frequency)
    if frequencies[0] > targets[0] or frequencies[-1] < targets[-1]:
        raise ValueError("Measurement does not cover the full scoring range")
    axis = [log2(hz) for hz in frequencies]
    response = []
    for hz in targets:
        idx = bisect_left(frequencies, hz)
        right = frequencies[idx]
        if idx == 0 or right == hz:
            response.append(by_frequency[right])
        else:
            left = frequencies[idx - 1]
            ratio = (log2(hz) - axis[idx - 1]) / (axis[idx] - axis[idx - 1])
            response.append(by_frequency[left] + ratio * (by_frequency[right] - by_frequency[left]))
    reference = median(response)
    return [level - reference for level in response]

@router.post("/rank")
def rank(session: Session):
    if session.maximum / session.minimum < 2:
        raise HTTPException(422, "Choose a range spanning at least one octave")
    if len({row.id for row in session.measurements}) != len(session.measurements):
        raise HTTPException(422, "Measurement IDs must be unique")
    count = round(12 * log2(session.maximum / session.minimum))
    targets = [session.minimum * (session.maximum / session.minimum) ** (index / count)
               for index in range(count)] + [session.maximum]
    seats, corners, issues = [], [], []
    for item in session.measurements:
        try:
            levels = interpolate(item.points, targets)
        except ValueError as error:
            issues.append({"id": item.id, "message": str(error)})
            continue
        rms = sqrt(sum(level**2 for level in levels) / len(levels))
        lowest = min(levels)
        entry = {"id": item.id, "score": round(rms + 0.25 * max(0, -lowest - 6), 2),
                 "rms": round(rms, 2), "lowest": round(lowest, 2), "lowestHz": round(targets[levels.index(lowest)], 1)}
        (seats if item.kind == "seat" else corners).append(entry)
    seats.sort(key=lambda seat: seat["score"])
    return {"seats": seats, "corners": corners, "issues": issues}
