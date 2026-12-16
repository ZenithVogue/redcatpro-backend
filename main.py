import math
import os
import random
import shutil
import tempfile
import json
import re
import subprocess
from pathlib import Path
from typing import Optional

import PIL.Image
import PIL.ImageDraw
import PIL.ImageFont
import imageio_ffmpeg
import edge_tts
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from moviepy.editor import (
    AudioFileClip,
    CompositeAudioClip,
    CompositeVideoClip,
    ImageClip,
    VideoFileClip,
    concatenate_videoclips,
)
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

# MoviePy 1.0.3 expects this Pillow alias, removed by newer Pillow versions.
if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

api = FastAPI()
# Wrap the entire ASGI app so CORS headers are also added to error responses.
# The frontend does not use cookies, so wildcard origins must use credentials=False.
app = CORSMiddleware(
    app=api,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _fit_to_canvas(clip, width: int, height: int):
    """Scale a source visual to fill the selected ratio, then center-crop it."""
    clip = clip.resize(height=height)
    if clip.w < width:
        clip = clip.resize(width=width)
    return clip.crop(
        x_center=clip.w / 2,
        width=width,
        y_center=clip.h / 2,
        height=height,
    )


@api.get("/")
def read_root():
    return {"status": "Red Cat Pro Backend is Running!"}


@api.post("/tts")
async def generate_tts(
    text: str = Form(...),
    voice: str = Form("my-MM-ThihaNeural"),
):
    tts_text = text.strip()
    if not tts_text:
        raise HTTPException(status_code=400, detail="Text must not be empty.")
    tts_voice = voice.strip()
    if not tts_voice:
        raise HTTPException(status_code=400, detail="Voice must not be empty.")

    print(f"Generating TTS for: {text}", flush=True)
    workdir = tempfile.mkdtemp(prefix="redcat-tts-")
    output_path = os.path.join(workdir, "generated-voice.mp3")
    try:
        communicator = edge_tts.Communicate(tts_text, tts_voice)
        await communicator.save(output_path)
        if not os.path.isfile(output_path) or os.path.getsize(output_path) == 0:
            raise RuntimeError("The TTS service returned an empty audio file.")

        return FileResponse(
            output_path,
            media_type="audio/mpeg",
            filename="generated-voice.mp3",
            background=BackgroundTask(shutil.rmtree, workdir, ignore_errors=True),
        )
    except HTTPException:
        shutil.rmtree(workdir, ignore_errors=True)
        raise
    except Exception:
        shutil.rmtree(workdir, ignore_errors=True)
        raise HTTPException(
            status_code=502,
            detail="Text-to-speech generation failed. Please check the text and voice, then try again.",
        )


AUTO_CATEGORY_SCRIPTS = {
    "motivation": [
        "အောင်မြင်မှုဆိုတာ တစ်ညတည်းနဲ့ ရောက်လာတာ မဟုတ်ပါဘူး။ နေ့တိုင်း မရပ်မနား ကြိုးစားတဲ့ ခြေလှမ်းသေးသေးလေးတွေကပဲ မင်းကို ပန်းတိုင်ဆီ ခေါ်ဆောင်သွားမှာပါ။",
        "အခက်အခဲတွေ ကြုံလာတဲ့အခါ အရှုံးပေးဖို့ မဟုတ်ဘဲ သင်ယူဖို့ အခွင့်အရေးလို့ မြင်ကြည့်ပါ။ မင်းရဲ့ အားထုတ်မှုတိုင်းဟာ အနာဂတ်အတွက် ရင်းနှီးမြှုပ်နှံမှု ဖြစ်ပါတယ်။",
        "ဒီနေ့ လုပ်နိုင်တဲ့ အရာလေးတစ်ခုကို အခုစလိုက်ပါ။ ယုံကြည်မှု၊ စည်းကမ်းနဲ့ ဇွဲရှိရင် မင်းရဲ့ အိပ်မက်တွေကို တကယ်ဖြစ်လာစေနိုင်ပါတယ်။",
    ],
    "business": [
        "စီးပွားရေးလုပ်ငန်းတစ်ခုရဲ့ အခြေခံက ဖောက်သည်တွေရဲ့ တကယ့်လိုအပ်ချက်ကို နားလည်ပေးနိုင်ခြင်းပါ။ ပြဿနာတစ်ခုကို ပိုကောင်းတဲ့နည်းလမ်းနဲ့ ဖြေရှင်းပေးနိုင်ရင် ယုံကြည်မှုကို တည်ဆောက်နိုင်ပါတယ်။",
        "အောင်မြင်တဲ့ လုပ်ငန်းရှင်တွေဟာ စိတ်ကူးတစ်ခုတည်းကို မမှီခိုကြပါဘူး။ စမ်းသပ်တယ်၊ ရလဒ်ကိုတိုင်းတာတယ်၊ သင်ယူပြီး ပြန်လည်ပြင်ဆင်ကြပါတယ်။",
        "သေးငယ်တဲ့ ခြေလှမ်းကနေ စပြီး တန်ဖိုးရှိတဲ့ ဝန်ဆောင်မှုကို တစိုက်မတ်မတ် ပေးပါ။ ဖောက်သည်ရဲ့ ယုံကြည်မှုက ရေရှည်တိုးတက်မှုရဲ့ အရေးကြီးဆုံး အရင်းအနှီးဖြစ်ပါတယ်။",
    ],
    "health": [
        "ကျန်းမာရေးကောင်းဖို့ အပြောင်းအလဲကြီးတွေကို တစ်ခါတည်း လုပ်စရာမလိုပါဘူး။ နေ့စဉ် လမ်းလျှောက်ခြင်း၊ ရေလုံလောက်စွာ သောက်ခြင်းနဲ့ အိပ်ချိန်မှန်ခြင်းက အစပြုနိုင်ပါတယ်။",
        "ကိုယ်ခန္ဓာရဲ့ အချက်ပြမှုတွေကို နားထောင်ပါ။ အာဟာရမျှတတဲ့ အစားအစာနဲ့ အနားယူချိန်ပေးခြင်းက စွမ်းအင်ကို ပြန်လည်ဖြည့်တင်းပေးပါတယ်။",
        "ဒီနေ့ ကိုယ့်အတွက် ကျန်းမာတဲ့ ရွေးချယ်မှုတစ်ခု လုပ်လိုက်ပါ။ သေးငယ်တဲ့ အလေ့အကျင့်ကောင်းတွေကို ဆက်လုပ်သွားရင် အချိန်ကြာလာတာနဲ့အမျှ ကြီးမားတဲ့ အကျိုးကျေးဇူးကို ရရှိနိုင်ပါတယ်။",
    ],
    "story": [
        "တစ်ခါတုန်းက တောင်ပေါ်ရွာလေးတစ်ရွာမှာ မိုးခေါင်မှုကြောင့် လူတိုင်း စိတ်ပူနေကြပါတယ်။ အဲဒီရွာမှာ မေသက်ဆိုတဲ့ ကလေးမလေးတစ်ယောက် နေထိုင်ခဲ့ပါတယ်။",
        "မေသက်က ရေစီးသံကို လိုက်ရှာရင်း တောင်ခြေက ကျောက်တုံးတွေအောက်မှာ ရေစမ်းလေးတစ်ခုကို တွေ့ခဲ့ပါတယ်။ သူမတစ်ယောက်တည်း မနိုင်တာကြောင့် ရွာသားတွေကို ခေါ်ပြီး လမ်းကြောင်းဖော်ဖို့ အတူတကွ ကြိုးစားခဲ့ကြပါတယ်။",
        "ရက်အနည်းငယ်ကြာတော့ ရေဟာ ရွာထဲကို ပြန်ရောက်လာခဲ့ပါတယ်။ လူတိုင်းက မေသက်ကို ကျေးဇူးတင်ကြပြီး စုပေါင်းကြိုးစားမှုရဲ့ တန်ဖိုးကို သင်ယူခဲ့ကြပါတယ်။",
    ],
}

AUTO_ALLOWED_VOICES = {
    "my-MM-ThihaNeural",
    "my-MM-NilarNeural",
    "en-US-AndrewNeural",
    "en-US-AriaNeural",
    "en-US-GuyNeural",
    "th-TH-NiwatNeural",
    "th-TH-PremwadeeNeural",
}


def _create_auto_placeholder_images(workdir: str, width: int, height: int) -> list[str]:
    """Create four lightweight, abstract placeholder stills without external downloads."""
    palette = [
        (25, 31, 74), (93, 35, 111), (17, 105, 115), (157, 64, 52),
        (35, 81, 124), (112, 84, 34), (57, 45, 105), (19, 111, 83),
    ]
    rng = random.SystemRandom()
    paths = []
    for index in range(4):
        first, second = rng.sample(palette, 2)
        image = PIL.Image.new("RGB", (width, height))
        draw = PIL.ImageDraw.Draw(image)
        band = max(1, height // 180)
        for y in range(0, height, band):
            amount = y / max(1, height - 1)
            color = tuple(round(first[channel] * (1 - amount) + second[channel] * amount) for channel in range(3))
            draw.rectangle((0, y, width, min(height, y + band)), fill=color)

        accent = rng.choice(palette)
        radius = max(width, height) // 3
        offset_x = rng.randint(-radius, width - radius // 2)
        offset_y = rng.randint(-radius, height - radius // 2)
        draw.ellipse((offset_x, offset_y, offset_x + radius * 2, offset_y + radius * 2), fill=accent)
        draw.rounded_rectangle(
            (int(width * 0.08), int(height * 0.72), int(width * 0.92), int(height * 0.78)),
            radius=max(2, height // 80),
            fill=(255, 255, 255),
        )
        path = os.path.join(workdir, f"auto-visual-{index + 1}.png")
        image.save(path, format="PNG", optimize=True)
        paths.append(path)
    return paths


def _atempo_audio(input_path: str, output_path: str, speed: float) -> str:
    """Apply pitch-preserving speed with ffmpeg's atempo filter."""
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [ffmpeg, "-y", "-i", input_path, "-filter:a", f"atempo={speed}", "-vn", output_path],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    return output_path


def _parse_captions(raw: str) -> list[dict]:
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return []
    if isinstance(parsed, list):
        items = parsed
    elif isinstance(parsed, dict):
        items = parsed.get("items", [])
        if not isinstance(items, list):
            items = []
        global_style = parsed.get("global", {})
        if isinstance(global_style, dict):
            items = [{**global_style, **item} for item in items if isinstance(item, dict)]
    else:
        return []
    return [item for item in items if isinstance(item, dict) and str(item.get("text", "")).strip()
            and item.get("role") != "title" and not item.get("is_title") and item.get("type") != "title"]


def _font_for_size(size: int, font_name: str = "NotoSansMyanmar-Bold"):
    font_files = {
        "NotoSansMyanmar-Bold": "NotoSansMyanmar-Bold.ttf",
        "Noto Sans Myanmar Bold": "NotoSansMyanmar-Bold.ttf",
        "Inter": "Inter-Regular.ttf",
        "Inter-Regular": "Inter-Regular.ttf",
        "Inter-Regular.ttf": "Inter-Regular.ttf",
        "Serif": "DejaVuSerif.ttf",
        "Monospace": "DejaVuSansMono.ttf",
    }
    file_name = font_files.get(str(font_name or ""), str(font_name or ""))
    font_path = Path(__file__).parent / "assets" / file_name
    if font_path.is_file():
        try:
            return PIL.ImageFont.truetype(str(font_path), size=size)
        except OSError:
            pass
    print(f"Warning: watermark font {font_name!r} unavailable; using PIL default font.", flush=True)
    return PIL.ImageFont.load_default()


def _color(value, default):
    value = str(value or default)
    if not re.fullmatch(r"#[0-9a-fA-F]{6,8}", value):
        return default
    return value


def _caption_clips(raw: str, width: int, height: int, duration: float, workdir: str):
    clips = []
    for index, item in enumerate(_parse_captions(raw)):
        try:
            start = max(0.0, float(item.get("start", 0)))
            end = min(duration, float(item.get("end", duration)))
            if end <= start:
                continue
            size = max(1, int(float(item.get("font_size", item.get("size", 18)))))
            font = _font_for_size(size)
            text = str(item.get("text", "")).strip()
            stroke = max(0, int(float(item.get("outline_width", item.get("outlineWidth", 2)))))
            draw_probe = PIL.ImageDraw.Draw(PIL.Image.new("RGBA", (1, 1)))
            bbox = draw_probe.textbbox((0, 0), text, font=font, stroke_width=stroke)
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]
            pad_x = max(0, min(60, int(float(item.get("box_pad_x", 12)))))
            pad_y = max(0, min(60, int(float(item.get("box_pad_y", 6)))))
            box_w, box_h = text_w + pad_x * 2, text_h + pad_y * 2
            position = item.get("position") if isinstance(item.get("position"), dict) else {}
            x = position.get("x")
            y = position.get("y")
            if x is None:
                x = (width - box_w) / 2
            elif 0 <= float(x) <= 1:
                x = float(x) * width
            if y is None:
                y = height - box_h - max(12, int(height * 0.08))
            elif 0 <= float(y) <= 1:
                y = float(y) * height
            x, y = int(max(0, min(width - box_w, float(x)))), int(max(0, min(height - box_h, float(y))))
            image = PIL.Image.new("RGBA", (width, height), (0, 0, 0, 0))
            draw = PIL.ImageDraw.Draw(image)
            bg_enabled = bool(item.get("bg_enabled", item.get("enabled", False)))
            if bg_enabled:
                bg = _color(item.get("bg_color"), "#000000")
                opacity = max(0, min(255, int(float(item.get("bg_opacity", 0.7)) * 255)))
                draw.rounded_rectangle((x, y, x + box_w, y + box_h), radius=max(0, int(float(item.get("corner_radius", 5)))), fill=bg[:7] + f"{opacity:02x}")
            draw.text((x + pad_x - bbox[0], y + pad_y - bbox[1]), text, font=font,
                      fill=_color(item.get("color"), "#FFD700"),
                      stroke_width=stroke, stroke_fill=_color(item.get("outline_color"), "#000000"))
            png = os.path.join(workdir, f"caption-{index}.png")
            image.save(png, "PNG")
            clip = ImageClip(png).set_start(start).set_duration(end - start)
            clips.append(clip)
        except (TypeError, ValueError, OSError) as exc:
            print(f"Skipping invalid caption {index}: {exc}", flush=True)
    return clips


def _position_for(position: str, width: int, height: int, clip):
    margin = 12
    position = position if position in {"top-left", "top-right", "bottom-left", "bottom-right", "center"} else "top-right"
    if position == "top-left": return (margin, margin)
    if position == "top-right": return (width - clip.w - margin, margin)
    if position == "bottom-left": return (margin, height - clip.h - margin)
    if position == "bottom-right": return (width - clip.w - margin, height - clip.h - margin)
    return ((width - clip.w) // 2, (height - clip.h) // 2)


def _text_watermark_clip(text: str, position: str, width: int, height: int, duration: float, workdir: str, font_name: str = "NotoSansMyanmar-Bold", font_size: int = 0, opacity: float = 0.5, color: str = "#ffffff"):
    text = text.strip()
    if not text:
        return None
    size = max(14, int(font_size)) if int(font_size or 0) > 0 else max(14, int(min(width, height) * 0.035))
    font = _font_for_size(size, font_name)
    probe = PIL.ImageDraw.Draw(PIL.Image.new("RGBA", (1, 1)))
    bbox = probe.textbbox((0, 0), text, font=font, stroke_width=1)
    image = PIL.Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = PIL.ImageDraw.Draw(image)
    temp = PIL.Image.new("RGBA", (bbox[2] - bbox[0] + 8, bbox[3] - bbox[1] + 8), (0, 0, 0, 0))
    temp_draw = PIL.ImageDraw.Draw(temp)
    alpha = max(0, min(255, int(float(opacity) * 255)))
    text_color = _color(color, "#ffffff")[:7]
    temp_draw.text((4 - bbox[0], 4 - bbox[1]), text, font=font, fill=f"{text_color}{alpha:02x}", stroke_width=1, stroke_fill=f"#000000{alpha:02x}")
    x, y = _position_for(position, width, height, ImageClip(temp))
    image.alpha_composite(temp, (int(x), int(y)))
    png = os.path.join(workdir, "watermark-text.png")
    image.save(png, "PNG")
    return ImageClip(png).set_duration(duration)


def _compose_layers(base_video, width: int, height: int, duration: float, workdir: str, captions_data: str, logo_path: str | None, logo_position: str, logo_width: int, logo_opacity: float, watermark_text: str, watermark_font: str = "NotoSansMyanmar-Bold", watermark_size: int = 0, watermark_position: str = "bottom-right", watermark_opacity: float = 0.5, watermark_color: str = "#ffffff"):
    layers = [base_video]
    layers.extend(_caption_clips(captions_data, width, height, duration, workdir))
    if logo_path:
        logo_clip = ImageClip(logo_path).resize(width=max(20, min(500, int(logo_width)))).set_duration(duration)
        logo_clip = logo_clip.set_opacity(max(0.0, min(1.0, float(logo_opacity))))
        logo_clip = logo_clip.set_position(lambda t: _position_for(logo_position, width, height, logo_clip))
        layers.append(logo_clip)
    watermark = _text_watermark_clip(watermark_text, watermark_position, width, height, duration, workdir, watermark_font, watermark_size, watermark_opacity, watermark_color)
    if watermark is not None:
        layers.append(watermark)
    return CompositeVideoClip(layers, size=(width, height))


def _render_auto_video(audio_path: str, image_paths: list[str], output_path: str, ratio: str, workdir: str, speed: float = 1.0, captions_data: str = "{}", logo_path: str | None = None, logo_position: str = "top-right", logo_width: int = 100, logo_opacity: float = 1.0, watermark_text: str = "", watermark_font: str = "NotoSansMyanmar-Bold", watermark_size: int = 0, watermark_position: str = "bottom-right", watermark_opacity: float = 0.5, watermark_color: str = "#ffffff") -> float:
    """Render generated stills and all export overlays. Idea titles are UI-only and never rendered in the export."""
    resolutions = {"16-9": (1280, 720), "9-16": (720, 1280), "1-1": (720, 720)}
    width, height = resolutions.get(ratio, resolutions["16-9"])
    opened_clips = []
    verified_video = None
    try:
        sped_audio = os.path.join(workdir, "auto-sped-audio.mp3")
        _atempo_audio(audio_path, sped_audio, speed)
        audio_clip = AudioFileClip(sped_audio)
        opened_clips.append(audio_clip)
        duration = float(audio_clip.duration or 0)
        if not math.isfinite(duration) or duration <= 0:
            raise RuntimeError("Generated voice audio has no valid duration.")
        scene_duration = duration / len(image_paths)
        visuals, elapsed = [], 0.0
        for index, image_path in enumerate(image_paths):
            segment_duration = duration - elapsed if index == len(image_paths) - 1 else scene_duration
            source_image = ImageClip(image_path).set_duration(segment_duration)
            fitted_image = _fit_to_canvas(source_image, width, height).set_duration(segment_duration)
            opened_clips.extend([source_image, fitted_image])
            visuals.append(fitted_image)
            elapsed += segment_duration
        video_track = concatenate_videoclips(visuals, method="chain").set_duration(duration)
        final_video = _compose_layers(video_track, width, height, duration, workdir, captions_data, logo_path, logo_position, logo_width, logo_opacity, watermark_text, watermark_font, watermark_size, watermark_position, watermark_opacity, watermark_color).set_audio(audio_clip)
        opened_clips.extend([video_track, final_video])
        final_video.write_videofile(output_path, fps=24, codec="libx264", audio_codec="aac", preset="ultrafast", temp_audiofile=os.path.join(workdir, "auto-temp-audio.m4a"), remove_temp=True, logger=None)
        verified_video = VideoFileClip(output_path)
        encoded_duration = verified_video.duration
        if encoded_duration is None or not math.isfinite(float(encoded_duration)) or float(encoded_duration) <= 0:
            raise RuntimeError("The generated MP4 has no valid video duration.")
        if verified_video.audio is None or not verified_video.audio.duration:
            raise RuntimeError("The generated MP4 has no audio stream.")
        return duration
    finally:
        if verified_video is not None: verified_video.close()
        for clip in reversed(opened_clips):
            try: clip.close()
            except Exception: pass


@api.post("/generate-auto")
async def generate_auto_video(
    mode: str = Form(...),
    content: str = Form(...),
    voice: str = Form("my-MM-ThihaNeural"),
    ratio: str = Form("16-9"),
    speed: float = Form(1.0),
    captions_data: str = Form("{}"),
    watermark_text: str = Form(""),
    watermark_font: str = Form("NotoSansMyanmar-Bold"),
    watermark_size: int = Form(0),
    watermark_position: str = Form("bottom-right"),
    watermark_opacity: float = Form(0.5),
    watermark_color: str = Form("#ffffff"),
    logo: Optional[UploadFile] = File(None),
    logo_position: str = Form("top-right"),
    logo_width: int = Form(100),
    logo_opacity: float = Form(1.0),
):
    """Generate Edge TTS audio and compose it with locally-created AI-style visuals."""
    selected_mode = mode.strip().lower()
    provided_content = content.strip()
    selected_voice = voice.strip() or "my-MM-ThihaNeural"
    selected_ratio = ratio.strip()
    if selected_mode not in {"script", "category"}:
        raise HTTPException(status_code=422, detail="Mode must be 'script' or 'category'.")
    if selected_voice not in AUTO_ALLOWED_VOICES:
        raise HTTPException(status_code=422, detail="The selected voice is not supported.")
    if selected_ratio not in {"16-9", "9-16", "1-1"}:
        raise HTTPException(status_code=422, detail="Ratio must be 16-9, 9-16, or 1-1.")
    if not 0.5 <= speed <= 2.0:
        raise HTTPException(status_code=422, detail="Speed must be between 0.5 and 2.0.")

    if selected_mode == "script":
        if not provided_content:
            raise HTTPException(status_code=400, detail="Script content must not be empty.")
        if len(provided_content) > 5000:
            raise HTTPException(status_code=413, detail="Script must be 5,000 characters or fewer.")
        script_text = provided_content
    else:
        category = provided_content.lower()
        if category in AUTO_CATEGORY_SCRIPTS:
            script_text = "\n\n".join(AUTO_CATEGORY_SCRIPTS[category])
        else:
            # Custom categories are accepted as optional client input while the
            # existing endpoint and response shape remain unchanged.
            script_text = "\n\n".join([
                f"ဒီနေ့ {provided_content} အကြောင်း အရေးကြီးတဲ့ အချက်တွေကို လေ့လာကြပါမယ်။",
                f"{provided_content} ကို နားလည်ဖို့ အခြေခံအချက်တွေကို တစ်ဆင့်ချင်း စဉ်းစားကြည့်ပါ။",
                f"အသိပညာကို လက်တွေ့အသုံးချပြီး {provided_content} နဲ့ ပတ်သက်တဲ့ ရလဒ်ကောင်းတွေ ဖန်တီးလိုက်ပါ။",
            ])

    workdir = tempfile.mkdtemp(prefix="redcat-auto-")
    output_path = os.path.join(workdir, "redcat-auto-video.mp4")
    response_ready = False
    try:
        audio_path = os.path.join(workdir, "generated-voice.mp3")
        print(f"Auto-Studio: generating {selected_mode} script with voice {selected_voice}.", flush=True)
        await edge_tts.Communicate(script_text, selected_voice).save(audio_path)
        if not os.path.isfile(audio_path) or os.path.getsize(audio_path) == 0:
            raise RuntimeError("The TTS service returned an empty audio file.")

        width, height = {"16-9": (1280, 720), "9-16": (720, 1280), "1-1": (720, 720)}[selected_ratio]
        image_paths = _create_auto_placeholder_images(workdir, width, height)
        logo_path = None
        if logo is not None and logo.filename:
            logo_path = os.path.join(workdir, "auto-logo" + (Path(logo.filename).suffix or ".png"))
            with open(logo_path, "wb") as destination: shutil.copyfileobj(logo.file, destination)
        await run_in_threadpool(_render_auto_video, audio_path, image_paths, output_path, selected_ratio, workdir, speed, captions_data, logo_path, logo_position, logo_width, logo_opacity, watermark_text, watermark_font, watermark_size, watermark_position, watermark_opacity, watermark_color)
        response = FileResponse(
            output_path,
            media_type="video/mp4",
            filename="redcat-auto-video.mp4",
            background=BackgroundTask(shutil.rmtree, workdir, ignore_errors=True),
        )
        response_ready = True
        return response
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Auto-Studio generation error: {exc}", flush=True)
        raise HTTPException(
            status_code=500,
            detail="Auto-Studio could not create the video. Please try again.",
        ) from exc
    finally:
        if not response_ready:
            shutil.rmtree(workdir, ignore_errors=True)


@api.options("/generate")
def generate_options():
    # CORS middleware normally handles browser preflights before routing.
    # This also keeps plain OPTIONS probes from returning 405 Method Not Allowed.
    return Response(status_code=204)


@api.post("/generate")
def generate_video(
    audio: UploadFile = File(...),
    bgm: Optional[UploadFile] = File(None),
    visual: UploadFile = File(...),
    ratio: str = Form("16-9"),
    captions_data: str = Form("{}"),
    watermark_text: str = Form(""),
    watermark_font: str = Form("NotoSansMyanmar-Bold"),
    watermark_size: int = Form(0),
    watermark_position: str = Form("bottom-right"),
    watermark_opacity: float = Form(0.5),
    watermark_color: str = Form("#ffffff"),
    logo: Optional[UploadFile] = File(None),
    logo_position: str = Form("top-right"),
    logo_width: int = Form(100),
    logo_opacity: float = Form(1.0),
    speed: float = Form(1.0),
):
    if not 0.5 <= speed <= 2.0:
        raise HTTPException(status_code=422, detail="Speed must be between 0.5 and 2.0.")
    workdir = tempfile.mkdtemp(prefix="redcat-studio-")
    clips_to_close, response_ready = [], False
    try:
        audio_path = os.path.join(workdir, "audio" + (Path(audio.filename or "").suffix or ".bin"))
        visual_path = os.path.join(workdir, "visual" + (Path(visual.filename or "").suffix or ".bin"))
        with open(audio_path, "wb") as destination: shutil.copyfileobj(audio.file, destination)
        with open(visual_path, "wb") as destination: shutil.copyfileobj(visual.file, destination)
        bgm_path = None
        if bgm is not None and bgm.filename:
            bgm_path = os.path.join(workdir, "bgm" + (Path(bgm.filename).suffix or ".bin"))
            with open(bgm_path, "wb") as destination: shutil.copyfileobj(bgm.file, destination)
        logo_path = None
        if logo is not None and logo.filename:
            logo_path = os.path.join(workdir, "logo" + (Path(logo.filename).suffix or ".png"))
            with open(logo_path, "wb") as destination: shutil.copyfileobj(logo.file, destination)
        width, height = {"16-9": (1280, 720), "9-16": (720, 1280), "1-1": (720, 720)}.get(ratio, (1280, 720))
        sped_audio_path = os.path.join(workdir, "sped-audio.mp3")
        _atempo_audio(audio_path, sped_audio_path, speed)
        audio_clip = AudioFileClip(sped_audio_path)
        clips_to_close.append(audio_clip)
        duration = float(audio_clip.duration or 0)
        if not math.isfinite(duration) or duration <= 0: raise HTTPException(status_code=422, detail="The uploaded audio has no valid duration.")
        visual_extension = Path(visual.filename or "").suffix.lower()
        if visual_extension in (".mp4", ".mov", ".m4v", ".webm", ".avi", ".gif"):
            source_visual = VideoFileClip(visual_path); clips_to_close.append(source_visual); visual_clip = source_visual
        else:
            visual_clip = ImageClip(visual_path).set_duration(duration)
        visual_duration = getattr(visual_clip, "duration", None)
        if visual_duration is None or not math.isfinite(float(visual_duration)) or float(visual_duration) <= 0:
            raise HTTPException(status_code=422, detail="The uploaded visual has no valid duration.")
        if float(visual_duration) < duration: visual_clip = visual_clip.loop(duration=duration)
        elif float(visual_duration) > duration: visual_clip = visual_clip.subclip(0, duration)
        visual_clip = visual_clip.set_duration(duration); clips_to_close.append(visual_clip)
        base_video = _fit_to_canvas(visual_clip, width, height); clips_to_close.append(base_video)
        if bgm_path:
            sped_bgm = os.path.join(workdir, "sped-bgm.mp3")
            _atempo_audio(bgm_path, sped_bgm, speed)
            bgm_clip = AudioFileClip(sped_bgm).volumex(0.3); clips_to_close.append(bgm_clip)
            if bgm_clip.duration < duration: bgm_clip = bgm_clip.loop(duration=duration)
            else: bgm_clip = bgm_clip.subclip(0, duration)
            clips_to_close.append(bgm_clip)
            final_audio = CompositeAudioClip([audio_clip, bgm_clip]); clips_to_close.append(final_audio)
        else: final_audio = audio_clip
        final_video = _compose_layers(base_video, width, height, duration, workdir, captions_data, logo_path, logo_position, logo_width, logo_opacity, watermark_text, watermark_font, watermark_size, watermark_position, watermark_opacity, watermark_color).set_duration(duration).set_audio(final_audio)
        clips_to_close.append(final_video)
        output_path = os.path.join(workdir, "output.mp4")
        final_video.write_videofile(output_path, fps=24, codec="libx264", audio_codec="aac", preset="ultrafast", temp_audiofile=os.path.join(workdir, "temp-audio.m4a"), remove_temp=True, logger=None)
        if not os.path.isfile(output_path) or os.path.getsize(output_path) == 0: raise RuntimeError("MoviePy did not produce a non-empty MP4 output.")
        verified = VideoFileClip(output_path)
        try:
            if verified.duration is None or not math.isfinite(float(verified.duration)) or float(verified.duration) <= 0: raise RuntimeError("The encoded MP4 has no valid video duration.")
            if verified.audio is None or not verified.audio.duration: raise RuntimeError("The encoded MP4 has no valid audio stream duration.")
        finally: verified.close()
        response = FileResponse(output_path, media_type="video/mp4", filename="motivation_video.mp4", background=BackgroundTask(shutil.rmtree, workdir, ignore_errors=True))
        response_ready = True
        return response
    except HTTPException: raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Video generation failed: {exc}") from exc
    finally:
        for clip in reversed(clips_to_close):
            try: clip.close()
            except Exception: pass
        if not response_ready: shutil.rmtree(workdir, ignore_errors=True)
