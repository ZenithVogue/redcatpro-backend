import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

import PIL.Image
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
)
from starlette.background import BackgroundTask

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

    print(f"Generating TTS for: {text}", flush=True)
    workdir = tempfile.mkdtemp(prefix="redcat-tts-")
    output_path = os.path.join(workdir, "generated-voice.mp3")
    try:
        communicator = edge_tts.Communicate(
            tts_text,
            voice.strip() or "my-MM-ThihaNeural",
        )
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
    except Exception as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        raise HTTPException(
            status_code=502,
            detail=f"Text-to-speech generation failed: {exc}",
        ) from exc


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
    # Accepted for frontend compatibility; text overlays are temporarily skipped
    # to avoid ImageMagick/TextClip timeouts on Render's free tier.
    captions_data: str = Form("{}"),
    watermark_text: str = Form(""),
    logo: Optional[UploadFile] = File(None),
    logo_width: int = Form(100),
    logo_opacity: float = Form(1.0),
):
    workdir = tempfile.mkdtemp(prefix="redcat-studio-")
    clips_to_close = []
    response_ready = False

    try:
        audio_path = os.path.join(
            workdir, "audio" + (Path(audio.filename or "").suffix or ".bin")
        )
        visual_path = os.path.join(
            workdir, "visual" + (Path(visual.filename or "").suffix or ".bin")
        )
        with open(audio_path, "wb") as destination:
            shutil.copyfileobj(audio.file, destination)
        with open(visual_path, "wb") as destination:
            shutil.copyfileobj(visual.file, destination)

        bgm_path = None
        if bgm is not None and bgm.filename:
            bgm_path = os.path.join(
                workdir, "bgm" + (Path(bgm.filename).suffix or ".bin")
            )
            with open(bgm_path, "wb") as destination:
                shutil.copyfileobj(bgm.file, destination)

        logo_path = None
        if logo is not None and logo.filename:
            logo_path = os.path.join(
                workdir, "logo" + (Path(logo.filename).suffix or ".png")
            )
            with open(logo_path, "wb") as destination:
                shutil.copyfileobj(logo.file, destination)

        resolutions = {
            "16-9": (1280, 720),
            "9-16": (720, 1280),
            "1-1": (720, 720),
        }
        width, height = resolutions.get(ratio, resolutions["16-9"])

        audio_clip = AudioFileClip(audio_path)
        clips_to_close.append(audio_clip)
        duration = audio_clip.duration

        visual_extension = Path(visual.filename or "").suffix.lower()
        if visual_extension in (".mp4", ".mov", ".m4v", ".webm", ".avi", ".gif"):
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

        # Keep image logos enabled; captions_data and watermark_text are
        # deliberately not parsed or rendered on this fast-render path.
        final_video = base_video
        if logo_path:
            logo_clip = ImageClip(logo_path)
            logo_clip = logo_clip.resize(width=max(20, min(500, int(logo_width))))
            logo_clip = logo_clip.set_duration(duration)
            logo_clip = logo_clip.set_opacity(max(0.0, min(1.0, float(logo_opacity))))
            logo_clip = logo_clip.set_position(
                (max(0, width - logo_clip.w - 12), 12)
            )
            clips_to_close.append(logo_clip)
            final_video = CompositeVideoClip(
                [base_video, logo_clip], size=(width, height)
            )

        final_video = final_video.set_duration(duration).set_audio(final_audio)
        clips_to_close.append(final_video)

        output_path = os.path.join(workdir, "output.mp4")
        final_video.write_videofile(
            output_path,
            fps=24,
            codec="libx264",
            audio_codec="aac",
            preset="ultrafast",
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
        raise HTTPException(
            status_code=500,
            detail=f"Video generation failed: {exc}",
        ) from exc

    finally:
        for clip in reversed(clips_to_close):
            try:
                clip.close()
            except Exception:
                pass
        if not response_ready:
            shutil.rmtree(workdir, ignore_errors=True)
