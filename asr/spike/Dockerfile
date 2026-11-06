# Throwaway spike image (asr01). Deleted in asr02.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir torch==2.8.0 torchaudio==2.8.0 torchcodec==0.7.0 \
      pyannote.audio==4.0.7 faster-whisper==1.2.1 piper-tts==1.3.0 websockets
# ctranslate2 (faster-whisper) loads cuBLAS/cuDNN 12/9 from the wheels torch already ships
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.12/site-packages/nvidia/cublas/lib:/usr/local/lib/python3.12/site-packages/nvidia/cudnn/lib \
    HF_HOME=/models/hf PYTHONUNBUFFERED=1
WORKDIR /work
