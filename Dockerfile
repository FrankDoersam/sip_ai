FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libstdc++6 libgomp1 libasound2 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
RUN python -m py_compile app.py
COPY config/system_prompt.txt /app/config/system_prompt.txt
COPY config/config.example.json /app/config/config.example.json
RUN mkdir -p /app/logs
CMD ["python", "app.py"]
