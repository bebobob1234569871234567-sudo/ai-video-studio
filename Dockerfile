FROM python:3.11-slim

# تثبيت برنامج المونتاج FFmpeg على السيرفر
RUN apt-get update && apt-get install -y ffmpeg && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# إنشاء مجلدات الملفات
RUN mkdir -p uploads outputs

# تشغيل السيرفر على البورت القياسي لجوجل
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
