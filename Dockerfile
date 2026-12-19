FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 ca-certificates && rm -rf /var/lib/apt/lists/*
COPY deploy/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.16.0 && pip install --no-cache-dir -r /tmp/requirements.txt
RUN pip install --no-cache-dir langchain-groq==1.2.1 langchain-google-genai==4.6.0 langchain-openai==1.8.11 faiss-cpu
COPY backend ./backend
COPY frontend ./frontend
USER 1000:1000
EXPOSE 8015
CMD ["python","-m","uvicorn","backend.main:app","--host","0.0.0.0","--port","8015","--workers","1","--no-access-log"]
