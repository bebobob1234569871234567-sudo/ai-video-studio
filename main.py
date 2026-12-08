import os
import json
import time
import shutil
import subprocess
from typing import Optional
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from google import genai
from google.genai import types
from pydantic import BaseModel

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs("uploads", exist_ok=True)
os.makedirs("outputs", exist_ok=True)
app.mount("/outputs", StaticFiles(directory="outputs"), name="outputs")

# قراءة المفتاح بأمان من متغيرات البيئة (Environment Variables)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "YOUR_API_KEY_HERE")
client = genai.Client(api_key=GEMINI_API_KEY)

class EditCommand(BaseModel):
    action: str          # trim, grayscale, speed, text_overlay, unknown
    start_time: float
    end_time: float
    speed_factor: float
    overlay_text: str
    reply_message: str

# عرض واجهة الموقع الرئيسية مباشرة
@app.get("/")
async def serve_frontend():
    return FileResponse("index.html")

# نقطة الاتصال الموحدة (مونتاج + توليد فيديو)
@app.post("/process-video/")
async def process_video(
    mode: str = Form(...),          # 'edit' أو 'generate'
    prompt: str = Form(...),
    video: Optional[UploadFile] = File(None)
):
    timestamp = int(time.time())
    output_filename = f"result_{timestamp}.mp4"
    output_path = f"outputs/{output_filename}"

    # ==========================================
    # الوضع الأول: تصميم وتوليد فيديو من الصفر (Veo)
    # ==========================================
    if mode == "generate":
        try:
            # تحسين الوصف بالإنجليزية لنتيجة سينمائية أفضل عبر Gemini
            enhance_res = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=f"Translate and enhance this video idea into a detailed cinematic English prompt for AI video generation (return ONLY the English prompt): {prompt}"
            )
            cinematic_prompt = enhance_res.text.strip()

            # استدعاء نموذج Veo لتوليد الفيديو
            operation = client.models.generate_videos(
                model="veo-2.0-generate-001",
                prompt=cinematic_prompt,
                config=types.GenerateVideosConfig(
                    person_generation="allow_adult",
                    aspect_ratio="16:9",
                ),
            )

            # انتظار انتهاء التوليد
            while not operation.done:
                time.sleep(5)
                operation = client.operations.get(operation)

            generated_video = operation.response.generated_videos[0]
            generated_video.video.save(output_path)

            return {
                "status": "success",
                "reply": f"تم تصميم الفيديو بناءً على خيالك! 🎥✨\n(الوصف السينمائي المستخدم: {cinematic_prompt})",
                "video_url": f"/outputs/{output_filename}"
            }
        except Exception as e:
            return {
                "status": "error",
                "message": f"تعذر توليد الفيديو (تأكد من تفعيل Veo في حسابك): {str(e)}"
            }

    # ==========================================
    # الوضع الثاني: مونتاج فيديو موجود (Gemini + FFmpeg)
    # ==========================================
    elif mode == "edit":
        if not video:
            return {"status": "error", "message": "من فضلك ارفع فيديو الأول عشان أعمله مونتاج!"}

        input_path = f"uploads/in_{timestamp}_{video.filename}"
        with open(input_path, "wb") as buffer:
            shutil.copyfileobj(video.file, buffer)

        system_instruction = """
        أنت خبير مونتاج فيديو. حلل طلب المستخدم بدقة:
        - قص الفيديو: action = 'trim'، حدد start_time و end_time بالثواني.
        - أبيض وأسود: action = 'grayscale'.
        - تسريع الفيديو: action = 'speed'، حدد speed_factor (مثلا 2.0).
        - كتابة نص على الفيديو: action = 'text_overlay'، واكتب النص المطلوب في overlay_text.
        - اكتب رد مصري ودود في reply_message.
        """

        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_schema=EditCommand,
            ),
        )

        command = json.loads(response.text)

        try:
            action = command["action"]
            if action == "trim":
                duration = max(1.0, command["end_time"] - command["start_time"])
                cmd = ["ffmpeg", "-y", "-ss", str(command["start_time"]), "-i", input_path, "-t", str(duration), "-c", "copy", output_path]
                subprocess.run(cmd, check=True)

            elif action == "grayscale":
                cmd = ["ffmpeg", "-y", "-i", input_path, "-vf", "hue=s=0", output_path]
                subprocess.run(cmd, check=True)

            elif action == "speed":
                factor = command["speed_factor"] if command["speed_factor"] > 0 else 2.0
                pts = 1 / factor
                cmd = ["ffmpeg", "-y", "-i", input_path, "-filter:v", f"setpts={pts}*PTS", "-an", output_path]
                subprocess.run(cmd, check=True)

            elif action == "text_overlay":
                txt = command["overlay_text"].replace("'", "")
                cmd = [
                    "ffmpeg", "-y", "-i", input_path,
                    "-vf", f"drawtext=text='{txt}':fontcolor=white:fontsize=36:x=(w-text_w)/2:y=h-80:box=1:boxcolor=black@0.6",
                    output_path
                ]
                subprocess.run(cmd, check=True)
            else:
                shutil.copy(input_path, output_path)

            return {
                "status": "success",
                "reply": command["reply_message"],
                "video_url": f"/outputs/{output_filename}"
            }
        except Exception as e:
            return {"status": "error", "message": f"خطأ أثناء المونتاج: {str(e)}"}

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(app, host="0.0.0.0", port=port)
