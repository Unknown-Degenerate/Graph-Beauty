FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git openssh-client tzdata && rm -rf /var/lib/apt/lists/*
COPY scheduler.py /app/scheduler.py
ENTRYPOINT ["python", "-u", "/app/scheduler.py"]
