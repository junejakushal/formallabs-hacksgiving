FROM python:3.13-slim
WORKDIR /app
COPY app.py verifier.py ./
ENV PYTHONUNBUFFERED=1
CMD ["python3", "app.py"]
