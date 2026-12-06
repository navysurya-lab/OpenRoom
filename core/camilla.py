"""Generate a CamillaDSP 4.1 configuration from OpenRoom calibration data."""
import argparse
import json
import wave
from pathlib import Path

from .dsp import analysis, coefficients
from .main import Calibration

def configuration(profile, capture, playback, impulses=None):
    analyzed = analysis(profile.filters, profile.rate, [profile.left_gain, profile.right_gain])
    headroom = analyzed["recommendedHeadroom"] if profile.headroom is None else profile.headroom
    filters = {"headroom": {"type": "Gain", "parameters": {"gain": headroom}}}
    pipeline = [{"type": "Filter", "channels": [0, 1], "names": ["headroom"]}]
    for channel, side in enumerate(("left", "right")):
        gain = "gain_" + side
        names = [gain]
        filters[gain] = {"type": "Gain", "parameters": {
            "gain": getattr(profile, side + "_gain"),
            "inverted": getattr(profile, side + "_invert"),
        }}
        for index, row in enumerate(profile.filters, 1):
            if not row.enabled or row.channel not in (side.title(), "Stereo"):
                continue
            name = f"eq_{index}"
            numerator, denominator = coefficients(row, profile.rate)
            filters[name] = {"type": "Biquad", "parameters": {"type": "Free", **{
                key: value / denominator[0] for key, value in zip(
                    ("b0", "b1", "b2", "a1", "a2"), (*numerator, *denominator[1:])
                )
            }}}
            names.append(name)
        delay = getattr(profile, side + "_delay")
        if delay:
            delay_name = "delay_" + side
            filters[delay_name] = {"type": "Delay", "parameters": {"delay": delay, "unit": "ms", "subsample": True}}
            names.append(delay_name)
        if impulses and side in impulses:
            name = "fir_" + side
            path, input_channel = impulses[side]
            with wave.open(str(path), "rb") as audio:
                if audio.getframerate() != profile.rate:
                    raise ValueError(f"FIR sample rate does not match the profile: {path}")
                if audio.getnchannels() not in (1, 2) or input_channel >= audio.getnchannels() or not audio.getnframes():
                    raise ValueError(f"Invalid mono or stereo FIR channel: {path}")
            filters[name] = {"type": "Conv", "parameters": {"type": "Wav", "filename": str(path.resolve()), "channel": input_channel}}
            names.append(name)
        pipeline.append({"type": "Filter", "channels": [channel], "names": names})
    return {"devices": {"samplerate": profile.rate, "chunksize": 1024,
                        "capture": capture, "playback": playback},
            "filters": filters, "pipeline": pipeline}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("--capture", required=True, help="ALSA capture device")
    parser.add_argument("--playback", required=True, help="ALSA playback device")
    parser.add_argument("--format", default="S32_LE")
    parser.add_argument("--fir-left", type=Path)
    parser.add_argument("--fir-right", type=Path)
    parser.add_argument("--fir-stereo", type=Path)
    args = parser.parse_args()
    profile = Calibration.model_validate_json(args.profile.read_text())
    if args.fir_stereo and (args.fir_left or args.fir_right):
        parser.error("Choose a stereo FIR or separate channel files")
    impulses = {}
    if args.fir_stereo:
        impulses = {"left": (args.fir_stereo, 0), "right": (args.fir_stereo, 1)}
    else:
        if args.fir_left:
            impulses["left"] = (args.fir_left, 0)
        if args.fir_right:
            impulses["right"] = (args.fir_right, 0)
    if impulses and profile.headroom is None:
        parser.error("Set explicit headroom in the profile before applying FIR")
    def device(name):
        return {"type": "Alsa", "channels": 2, "device": name, "format": args.format}
    print(json.dumps(configuration(profile, device(args.capture), device(args.playback), impulses), indent=2))

if __name__ == "__main__":
    main()
