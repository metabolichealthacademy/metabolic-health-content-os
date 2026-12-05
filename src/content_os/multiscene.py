"""Local multi-scene rendering; all narration and artwork must be registered."""

import json
import subprocess
import textwrap
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from content_os.studio import WRITTEN

DESTINATIONS = ("youtube", "instagram", "facebook", "tiktok")
BRAND = "THE METABOLIC HEALTH ACADEMY"
FOOTER = "Educational only - not medical advice"


def timestamp(seconds: int) -> str:
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02},000"


def validate_plan(plan: dict, entries: dict) -> int:
    if set(plan) != {"scenes", "audio", "asset_digests"}:
        raise ValueError("Exact multi-scene plan required")
    scenes = plan["scenes"]
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= 12:
        raise ValueError("One to twelve scenes required")
    used = {plan["audio"]}
    duration = 0
    for scene in scenes:
        if set(scene) != {"image", "seconds", "caption"}:
            raise ValueError("Invalid scene")
        seconds, caption = scene["seconds"], scene["caption"]
        if type(seconds) is not int or not 1 <= seconds <= 60:
            raise ValueError("Invalid scene duration")
        if not isinstance(caption, str) or not caption.strip() or len(caption) > 140:
            raise ValueError("Caption must contain 1–140 characters")
        if any(not char.isprintable() for char in caption):
            raise ValueError("Caption must be printable text")
        if len(textwrap.wrap(caption, width=29)) > 5:
            raise ValueError("Caption exceeds safe layout")
        duration += seconds
        used.add(scene["image"])
    if duration > 60 or not used <= entries.keys():
        raise ValueError("Invalid duration or missing assets")
    if plan["asset_digests"] != {key: entries[key]["digest"] for key in used}:
        raise PermissionError("Script approval must bind exact source asset digests")
    return duration


def subtitles(scenes: list[dict]) -> str:
    start = 0
    parts = []
    for index, scene in enumerate(scenes, 1):
        end = start + scene["seconds"]
        parts.append(f"{index}\n{timestamp(start)} --> {timestamp(end)}\n{scene['caption']}\n")
        start = end
    return "\n".join(parts)


def run_ffmpeg(args: list[str], work: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", *args],
        cwd=work, check=True, timeout=180, capture_output=True,
    )


def render_scenes(work: Path, scenes: list[dict], duration: int, dustin: bool) -> None:
    """Inputs are fixed-name PNG files and a WAV copied from the private vault."""
    (work / "brand.txt").write_text(BRAND, encoding="utf-8")
    footer = FOOTER + ("\nDustin Beck - AI narrator, not a physician" if dustin else "")
    (work / "footer.txt").write_text(footer, encoding="utf-8")
    segments = []
    for index, scene in enumerate(scenes):
        (work / "caption.txt").write_text(
            "\n".join(textwrap.wrap(scene["caption"], width=29)), encoding="utf-8",
        )
        segment = f"scene-{index}.mp4"
        filters = (
            "scale=960:1120:force_original_aspect_ratio=decrease,"
            "pad=1080:1920:(ow-iw)/2:220:color=0x061B30,setsar=1,"
            "drawtext=textfile=brand.txt:expansion=none:fontcolor=0xD0AA55:"
            "fontsize=34:x=(w-tw)/2:y=100,"
            "drawtext=textfile=caption.txt:expansion=none:fontcolor=white:"
            "fontsize=48:line_spacing=12:x=(w-tw)/2:y=1390,"
            "drawtext=textfile=footer.txt:expansion=none:fontcolor=white:"
            "fontsize=27:line_spacing=8:x=(w-tw)/2:y=1760"
        )
        run_ffmpeg([
            "-protocol_whitelist", "file", "-f", "image2", "-c:v", "png",
            "-loop", "1", "-framerate", "30", "-pattern_type", "none",
            "-i", f"image-{index}.png", "-vf", filters,
            "-t", str(scene["seconds"]), "-an", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", "-threads", "2", "-preset", "fast",
            "-b:v", "2M", "-maxrate", "3M", "-bufsize", "6M", segment,
        ], work)
        segments.append(f"file '{segment}'")
    (work / "segments.txt").write_text("\n".join(segments) + "\n", encoding="ascii")
    run_ffmpeg([
        "-protocol_whitelist", "file", "-f", "concat", "-safe", "1", "-i", "segments.txt",
        "-protocol_whitelist", "file", "-f", "wav", "-i", "audio.wav",
        "-map", "0:v:0", "-map", "1:a:0", "-af", "apad", "-t", str(duration),
        "-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart", "video.mp4",
    ], work)


def platform_metadata(brief: dict) -> dict:
    metadata = brief.get("platform_metadata", {})
    if not metadata or not set(metadata) <= set(DESTINATIONS):
        raise ValueError("Select supported video destinations")
    for entry in metadata.values():
        if set(entry) != {"title", "caption", "cta"} or any(
            not isinstance(v, str) or not v.strip() or len(v) > 4000 for v in entry.values()
        ):
            raise ValueError("Complete reviewed platform metadata required")
        if WRITTEN not in entry["caption"]:
            raise ValueError("Full written disclaimer required in every caption")
    return metadata


def campaign_zip(manifest: dict, video: bytes) -> bytes:
    """Deterministic archive derived from the exact approved manifest and media."""
    files = {
        "master.mp4": video,
        "subtitles.srt": manifest["subtitles"].encode(),
        "manifest.json": json.dumps(manifest, sort_keys=True, indent=2).encode(),
        "references.json": json.dumps({
            "source_ids": manifest["brief"]["source_ids"],
            "claim_map": manifest["brief"]["claim_map"],
            "sources": manifest["brief"].get("sources", []),
        }, sort_keys=True, indent=2).encode(),
    }
    for destination, metadata in manifest["platform_metadata"].items():
        files[f"{destination}/metadata.json"] = json.dumps(
            metadata, sort_keys=True, indent=2,
        ).encode()
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_STORED) as archive:
        for name, data in sorted(files.items()):
            archive.writestr(ZipInfo(name), data)
    return output.getvalue()
