from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import os
import tempfile
import shutil
from moviepy.editor import AudioFileClip, ImageClip, VideoFileClip, CompositeAudioClip
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
# ==============================================================

app = FastAPI()
# ... ကျန်တဲ့ ကုဒ်တွေ အတိုင်းပဲ ထားပါ ...

app = FastAPI()

# CORS ဖွင့်ပေးထားတယ် (Vercel ကနေ လှမ်းခေါ်လို့ရအောင်)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_methods=["*"],
    allow_headers=["*"],
)

def _fit_to_canvas(clip, w, h):
    clip = clip.resize(height=h)
    if clip.w < w:
        clip = clip.resize(width=w)
    clip = clip.crop(x_center=clip.w / 2, width=w, y_center=clip.h / 2, height=h)
    return clip

@app.get("/")
def read_root():
    return {"status": "Red Cat Pro Backend is Running!"}

@app.post("/generate")
async def generate_video(
    audio: UploadFile = File(...),
    bgm: UploadFile = File(None),
    visual: UploadFile = File(...),
    ratio: str = Form("16-9")
):
    workdir = tempfile.mkdtemp()
    try:
        # 1. ဖိုင်တွေကို Save မယ်
        audio_path = os.path.join(workdir, audio.filename)
        with open(audio_path, "wb") as buffer:
            shutil.copyfileobj(audio.file, buffer)
            
        visual_path = os.path.join(workdir, visual.filename)
        with open(visual_path, "wb") as buffer:
            shutil.copyfileobj(visual.file, buffer)

        bgm_path = None
        if bgm and bgm.filename != "":
            bgm_path = os.path.join(workdir, bgm.filename)
            with open(bgm_path, "wb") as buffer:
                shutil.copyfileobj(bgm.file, buffer)

        # 2. Resolution သတ်မှတ်မယ်
        res_map = {"16-9": (1280, 720), "9-16": (720, 1280), "1-1": (720, 720)}
        w, h = res_map.get(ratio, (1280, 720))

        # 3. အသံဖိုင် ယူမယ်
        audio_clip = AudioFileClip(audio_path)
        duration = audio_clip.duration
        
        # 4. ပုံ သို့မဟုတ် GIF ယူမယ်
        ext = visual.filename.lower()
        if ext.endswith(('.mp4', '.webm', '.gif')):
            vis_clip = VideoFileClip(visual_path)
            if vis_clip.duration < duration:
                vis_clip = vis_clip.loop(duration=duration)
            else:
                vis_clip = vis_clip.subclip(0, duration)
        else:
            vis_clip = ImageClip(visual_path).set_duration(duration)

        vis_clip = _fit_to_canvas(vis_clip, w, h)

        # 5. BGM ရှိရင် ပေါင်းမယ်
        if bgm_path:
            bgm_clip = AudioFileClip(bgm_path).volumex(0.3)
            if bgm_clip.duration < duration:
                bgm_clip = bgm_clip.loop(duration=duration)
            else:
                bgm_clip = bgm_clip.subclip(0, duration)
            final_audio = CompositeAudioClip([audio_clip, bgm_clip])
        else:
            final_audio = audio_clip

        vis_clip = vis_clip.set_audio(final_audio)
        
                # ဗီဒီယို ထုတ်မယ် (Ultrafast ကနေ fast ကို ပြောင်းမယ်)
        out_path = os.path.join(workdir, "output.mp4")
        vis_clip.write_videofile(
            out_path, 
            fps=24, 
            codec="libx264", 
            audio_codec="aac", 
            preset="fast" # <--- ဒီနေရာကို ပြင်တယ်
        )

        # ဖိုင်အရွယ်အစား စစ်မယ် (Debug အတွက်)
        file_size = os.path.getsize(out_path)
        print(f"Video generated! Size: {file_size} bytes")

        return FileResponse(out_path, media_type="video/mp4", filename="motivation_video.mp4")
        
    except Exception as e:
        print(f"Error: {e}")
        return {"error": str(e)}
