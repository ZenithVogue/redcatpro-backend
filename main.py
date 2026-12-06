import json
import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from PIL import ImageColor, Image, ImageDraw, ImageFont
import numpy as np
from starlette.background import BackgroundTask
from moviepy.editor import (
    AudioFileClip,
    CompositeAudioClip,
    CompositeVideoClip,
    ImageClip,
    TextClip,
    VideoFileClip,
)

# MoviePy 1.0.3 expects this Pillow alias, removed by newer Pillow versions.
import PIL.Image

if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS


logger = logging.getLogger(__name__)
app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


BURMESE_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/noto/NotoSansMyanmar-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansMyanmar-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMyanmarUI-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


def _find_text_font() -> Optional[str]:
    """Prefer a Myanmar-capable font when the host image has one installed."""
    for font_path in BURMESE_FONT_CANDIDATES:
        if os.path.isfile(font_path):
            return font_path
    return None


def _fit_to_canvas(clip, width: int, height: int):
    """Scale a source visual to fill the chosen ratio, then center-crop it."""
    clip = clip.resize(height=height)
    if clip.w < width:
        clip = clip.resize(width=width)
    return clip.crop(
        x_center=clip.w / 2,
        width=width,
        y_center=clip.h / 2,
        height=height,
    )


_TEXTCLIP_DISABLED = False


def _pillow_text_clip(text: str, font_size: int, color: str, font: Optional[str],
                      width: Optional[int] = None):
    """Render transparent text with Pillow/RAQM when ImageMagick is restricted."""
    has_myanmar = any(
        0x1000 <= ord(char) <= 0x109F
        or 0xAA60 <= ord(char) <= 0xAA7F
        or 0xA9E0 <= ord(char) <= 0xA9FF
        for char in text
    )
    if not has_myanmar:
        latin_font = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        font = latin_font if os.path.isfile(latin_font) else font
    text_layout = {"direction": "ltr", "language": "my"} if has_myanmar else {}
    try:
        font_obj = ImageFont.truetype(font, font_size) if font else ImageFont.load_default(size=font_size)
    except Exception:
        font_obj = ImageFont.load_default(size=font_size)

    scratch = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    measure_draw = ImageDraw.Draw(scratch)

    def text_width(value):
        try:
            return measure_draw.textlength(value, font=font_obj, **text_layout)
        except (TypeError, ValueError):
            return measure_draw.textlength(value, font=font_obj)

    lines = []
    max_text_width = max(1, (width or 2000) - 24)
    for paragraph in (text.splitlines() or [text]):
        has_spaces = " " in paragraph.strip()
        tokens = paragraph.split() if has_spaces else list(paragraph)
        line = ""
        for token in tokens:
            candidate = f"{line} {token}" if line and has_spaces else f"{line}{token}"
            if line and text_width(candidate) > max_text_width:
                lines.append(line)
                line = ""
            if text_width(token) > max_text_width:
                for char in token:
                    if line and text_width(line + char) > max_text_width:
                        lines.append(line)
                        line = ""
                    line += char
            else:
                line = f"{line} {token}".strip() if line and has_spaces else f"{line}{token}"
        lines.append(line)

    lines = lines or [text]
    bboxes = []
    for line in lines:
        try:
            bbox = measure_draw.textbbox((0, 0), line, font=font_obj, **text_layout)
        except (TypeError, ValueError):
            bbox = measure_draw.textbbox((0, 0), line, font=font_obj)
        bboxes.append(bbox)

    padding = 12
    canvas_width = width or max(padding * 2 + 1, max(box[2] - box[0] for box in bboxes) + padding * 2)
    line_gap = max(3, font_size // 6)
    line_heights = [max(font_size + 4, box[3] - box[1]) for box in bboxes]
    canvas_height = padding * 2 + sum(line_heights) + line_gap * (len(lines) - 1)
    canvas = Image.new("RGBA", (int(canvas_width), int(canvas_height)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    fill = ImageColor.getrgb(color)
    if len(fill) == 3:
        fill = (*fill, 255)

    y = padding
    for line, bbox, line_height in zip(lines, bboxes, line_heights):
        line_width = bbox[2] - bbox[0]
        x = (canvas_width - line_width) / 2 if width is not None else padding
        try:
            draw.text((x - bbox[0], y - bbox[1]), line, font=font_obj, fill=fill,
                      **text_layout)
        except (TypeError, ValueError):
            draw.text((x - bbox[0], y - bbox[1]), line, font=font_obj, fill=fill)
        y += line_height + line_gap

    return ImageClip(np.asarray(canvas), transparent=True)


def _make_text_clip(text: str, font_size: int, color: str, font: Optional[str],
                    width: Optional[int] = None, height: Optional[int] = None):
    """Prefer MoviePy TextClip; fall back to Pillow if ImageMagick blocks it."""
    global _TEXTCLIP_DISABLED
    options = {
        "txt": text,
        "fontsize": font_size,
        "color": color,
        "method": "caption" if width is not None else "label",
        "align": "center",
    }
    if font:
        options["font"] = font
    if width is not None:
        options["size"] = (width, height)
    if not _TEXTCLIP_DISABLED:
        try:
            return TextClip(**options)
        except Exception as exc:
            _TEXTCLIP_DISABLED = True
            logger.warning("MoviePy TextClip unavailable (%s); using Pillow for text overlays.", exc)
    return _pillow_text_clip(text, font_size, color, font, width)


def _safe_color(value, fallback="#FFFFFF") -> str:
    color = str(value or fallback)
    try:
        ImageColor.getrgb(color)
        return color
    except (ValueError, TypeError):
        return fallback


@app.get("/")
def read_root():
    return {"status": "Red Cat Pro Backend is Running!"}


@app.post("/generate")
async def generate_video(
    audio: UploadFile = File(...),
    bgm: Optional[UploadFile] = File(None),
    visual: UploadFile = File(...),
    ratio: str = Form("16-9"),
    captions_data: str = Form("{}"),
    logo: Optional[UploadFile] = File(None),
    watermark_text: str = Form(""),
    logo_width: int = Form(100),
    logo_opacity: float = Form(1.0),
):
    workdir = tempfile.mkdtemp(prefix="redcat-studio-")
    clips_to_close = []
    response_ready = False

    try:
        try:
            caption_settings = json.loads(captions_data or "{}")
            if not isinstance(caption_settings, dict):
                caption_settings = {}
        except (json.JSONDecodeError, TypeError):
            logger.warning("Invalid captions_data JSON; captions will be disabled.")
            caption_settings = {}

        # Save uploads using safe, server-generated filenames.
        audio_path = os.path.join(workdir, "audio" + (Path(audio.filename or "").suffix or ".bin"))
        visual_path = os.path.join(workdir, "visual" + (Path(visual.filename or "").suffix or ".bin"))
        with open(audio_path, "wb") as destination:
            shutil.copyfileobj(audio.file, destination)
        with open(visual_path, "wb") as destination:
            shutil.copyfileobj(visual.file, destination)

        bgm_path = None
        if bgm is not None and bgm.filename:
            bgm_path = os.path.join(workdir, "bgm" + (Path(bgm.filename).suffix or ".bin"))
            with open(bgm_path, "wb") as destination:
                shutil.copyfileobj(bgm.file, destination)

        logo_path = None
        if logo is not None and logo.filename:
            logo_path = os.path.join(workdir, "logo" + (Path(logo.filename).suffix or ".png"))
            with open(logo_path, "wb") as destination:
                shutil.copyfileobj(logo.file, destination)

        # Preserve the ratio tokens already sent by script.js.
        resolution_map = {
            "16-9": (1280, 720),
            "9-16": (720, 1280),
            "1-1": (720, 720),
        }
        width, height = resolution_map.get(ratio, resolution_map["16-9"])

        audio_clip = AudioFileClip(audio_path)
        clips_to_close.append(audio_clip)
        duration = audio_clip.duration

        visual_suffix = Path(visual.filename or "").suffix.lower()
        if visual_suffix in (".mp4", ".mov", ".m4v", ".webm", ".avi", ".gif"):
            source_visual = VideoFileClip(visual_path)
            clips_to_close.append(source_visual)
            if source_visual.duration < duration:
                visual_clip = source_visual.loop(duration=duration)
            else:
                visual_clip = source_visual.subclip(0, duration)
        else:
            visual_clip = ImageClip(visual_path).set_duration(duration)
        clips_to_close.append(visual_clip)

        base_video = _fit_to_canvas(visual_clip, width, height)
        clips_to_close.append(base_video)

        # Keep the original audio/BGM mixing behavior.
        if bgm_path:
            bgm_clip = AudioFileClip(bgm_path).volumex(0.3)
            clips_to_close.append(bgm_clip)
            if bgm_clip.duration < duration:
                bgm_clip = bgm_clip.loop(duration=duration)
            else:
                bgm_clip = bgm_clip.subclip(0, duration)
            clips_to_close.append(bgm_clip)
            final_audio = CompositeAudioClip([audio_clip, bgm_clip])
            clips_to_close.append(final_audio)
        else:
            final_audio = audio_clip

        overlays = []
        font_path = _find_text_font()

        # Caption: use the actual preview text, slider size, and selected color.
        caption_text = str(caption_settings.get("text") or "").strip()
        if caption_settings.get("enabled") and caption_text:
            try:
                font_size = max(8, min(128, int(float(caption_settings.get("size", 18)))))
                caption_color = _safe_color(caption_settings.get("color"), "#FFD700")
                caption_clip = _make_text_clip(
                    caption_text,
                    font_size=font_size,
                    color=caption_color,
                    font=font_path,
                    width=int(width * 0.9),
                    height=int(height * 0.24),
                ).set_duration(duration)
                caption_clip = caption_clip.set_position(
                    ("center", max(0, height - caption_clip.h - 28))
                )
                overlays.append(caption_clip)
                clips_to_close.append(caption_clip)
            except Exception:
                logger.exception(
                    "Caption rendering failed; continuing without the caption. "
                    "Install ImageMagick and Noto Sans Myanmar for Burmese text support."
                )

        # Logo: upper-right, default 100px wide. Respect the UI size/opacity settings.
        if logo_path:
            try:
                logo_clip = ImageClip(logo_path)
                logo_clip = logo_clip.resize(width=max(20, min(500, int(logo_width))))
                logo_clip = logo_clip.set_duration(duration)
                logo_clip = logo_clip.set_opacity(max(0.0, min(1.0, float(logo_opacity))))
                logo_clip = logo_clip.set_position(
                    (max(0, width - logo_clip.w - 12), 12)
                )
                overlays.append(logo_clip)
                clips_to_close.append(logo_clip)
            except Exception:
                logger.exception("Logo rendering failed; continuing without the logo.")

        # Watermark text: bottom-left at 50% opacity as requested.
        watermark = str(watermark_text or "").strip()
        if watermark:
            try:
                watermark_clip = _make_text_clip(
                    watermark,
                    font_size=22,
                    color="#FFFFFF",
                    font=font_path,
                )
                watermark_clip = watermark_clip.set_duration(duration).set_opacity(0.5)
                watermark_clip = watermark_clip.set_position(
                    (12, max(0, height - watermark_clip.h - 12))
                )
                overlays.append(watermark_clip)
                clips_to_close.append(watermark_clip)
            except Exception:
                logger.exception(
                    "Watermark rendering failed; continuing without the watermark."
                )

        if overlays:
            final_video = CompositeVideoClip([base_video, *overlays], size=(width, height))
        else:
            final_video = base_video
        final_video = final_video.set_duration(duration).set_audio(final_audio)
        clips_to_close.append(final_video)

        output_path = os.path.join(workdir, "output.mp4")
        final_video.write_videofile(
            output_path,
            fps=24,
            codec="libx264",
            audio_codec="aac",
            preset="fast",
            temp_audiofile=os.path.join(workdir, "temp-audio.m4a"),
            remove_temp=True,
            logger=None,
        )

        if not os.path.isfile(output_path) or os.path.getsize(output_path) == 0:
            raise RuntimeError("MoviePy did not produce a non-empty MP4 output.")

        response = FileResponse(
            output_path,
            media_type="video/mp4",
            filename="motivation_video.mp4",
            background=BackgroundTask(shutil.rmtree, workdir, ignore_errors=True),
        )
        response_ready = True
        return response

    except Exception as exc:
        logger.exception("Video generation failed.")
        raise HTTPException(status_code=500, detail=f"Video generation failed: {exc}") from exc

    finally:
        for clip in reversed(clips_to_close):
            try:
                clip.close()
            except Exception:
                pass
        if not response_ready:
            shutil.rmtree(workdir, ignore_errors=True)
