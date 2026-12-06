"""Design-time RBJ biquads. This module never processes playback samples."""
import cmath
import csv
import json
import math
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError

Kind = Literal["PK", "LS", "HS", "LP", "HP", "NO", "BP", "AP"]

class Filter(BaseModel):
    channel: Literal["Left", "Right", "Stereo"]
    type: Kind
    frequency: float = Field(ge=20, le=20000)
    gain: float = Field(0, ge=-24, le=24)
    q: float = Field(0.707, ge=0.1, le=30)
    enabled: bool = True

def coefficients(row, rate):
    angle = 2 * math.pi * row.frequency / rate
    cosine, sine = math.cos(angle), math.sin(angle)
    alpha = sine / (2 * row.q)
    gain = 10 ** (row.gain / 40)
    denominator = (1 + alpha, -2 * cosine, 1 - alpha)
    if row.type == "PK":
        return (1 + alpha * gain, -2 * cosine, 1 - alpha * gain), (1 + alpha / gain, -2 * cosine, 1 - alpha / gain)
    if row.type in ("LS", "HS"):
        sign = 1 if row.type == "LS" else -1
        plus, minus = gain + 1, gain - 1
        beta = 2 * math.sqrt(gain) * alpha
        return (
            gain * (plus - sign * minus * cosine + beta),
            2 * sign * gain * (minus - sign * plus * cosine),
            gain * (plus - sign * minus * cosine - beta),
        ), (
            plus + sign * minus * cosine + beta,
            -2 * sign * (minus + sign * plus * cosine),
            plus + sign * minus * cosine - beta,
        )
    low, high = 1 - cosine, 1 + cosine
    numerator = {
        "LP": (low / 2, low, low / 2), "HP": (high / 2, -high, high / 2),
        "NO": (1, -2 * cosine, 1), "BP": (alpha, 0, -alpha),
        "AP": (1 - alpha, -2 * cosine, 1 + alpha),
    }[row.type]
    return numerator, denominator

def analysis(filters, rate, gains):
    frequencies = [20 * 1000 ** (i / 959) for i in range(960)]
    result = {"frequency": frequencies}
    maximum = 0
    for channel, gain in zip(("Left", "Right"), gains):
        selected = [row for row in filters if row.enabled and row.channel in (channel, "Stereo")]
        if len(selected) > 64:
            raise HTTPException(422, f"{channel} exceeds 64 enabled filters")
        sections = [coefficients(row, rate) for row in selected]
        values = []
        for frequency in frequencies:
            z = cmath.exp(-2j * math.pi * frequency / rate)
            z2 = z * z
            db = gain
            for b, a in sections:
                transfer = (b[0] + b[1] * z + b[2] * z2) / (a[0] + a[1] * z + a[2] * z2)
                db += 20 * math.log10(max(1e-12, abs(transfer)))
            values.append(round(db, 4))
        result[channel.lower()] = values
        maximum = max(maximum, max(values))
    result["peakBoost"] = math.ceil(maximum * 10) / 10
    result["recommendedHeadroom"] = -result["peakBoost"]
    return result

REW = re.compile(r"Filter\s+\d+:\s+(ON|OFF)\s+(\w+)(.*)", re.I)
def parse_filters(text, channel):
    filters, errors = [], []
    def add(data, line):
        try:
            filters.append(Filter.model_validate(data))
        except ValidationError as exc:
            errors.append(f"Row {line}: " + "; ".join(
                f"{'.'.join(map(str, error['loc']))} {error['msg']}" for error in exc.errors()
            ))
    if text.lstrip().startswith(("[", "{")):
        try:
            data = json.loads(text)
            rows = data.get("filters") if isinstance(data, dict) else data
            if not isinstance(rows, list):
                raise ValueError("Expected an array of filters")
            for index, row in enumerate(rows, 1):
                add(row, index)
        except ValueError as error:
            errors.append(str(error))
        return {"filters": filters, "errors": errors}
    is_rew = bool(re.search(r"(?im)^\s*Filter\s+\d+:", text))
    for index, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if is_rew:
            match = REW.fullmatch(line)
            if not match:
                if line.lower().startswith("filter") and ":" in line:
                    errors.append(f"Row {index}: invalid REW filter")
                continue
            enabled, kind, rest = match.groups()
            if kind.upper() == "NONE" and enabled.upper() == "OFF":
                continue
            frequency = re.search(r"\bFc\s+([\d.]+)\s*Hz", rest, re.I)
            gain = re.search(r"\bGain\s+([-+\d.]+)\s*dB", rest, re.I)
            q = re.search(r"\bQ\s+([\d.]+)", rest, re.I)
            kind = kind.upper()
            if not frequency or (kind in {"PK", "LS", "HS"} and (not gain or not q)):
                errors.append(f"Row {index}: REW filter {kind} has unsupported or missing parameters")
                continue
            add(dict(channel=channel, type=kind, frequency=frequency[1], gain=gain[1] if gain else 0,
                     q=q[1] if q else 0.707, enabled=enabled.upper() == "ON"), index)
            continue
        cells = next(csv.reader([line])) if "," in line else line.split()
        cells = [cell.strip() for cell in cells]
        if cells[0].casefold() in ("channel", "type"):
            continue
        if len(cells) == 4:
            cells.insert(0, channel)
        if len(cells) != 5:
            errors.append(f"Row {index}: expected channel, type, frequency, gain and Q")
            continue
        side, kind, frequency, gain, q = cells
        add(dict(channel=side.title(), type=kind.upper(), frequency=frequency, gain=gain, q=q), index)
    return {"filters": filters, "errors": errors}
