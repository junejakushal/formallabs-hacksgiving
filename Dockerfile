FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py verifier.py github_access.py ./
ENV PYTHONUNBUFFERED=1
CMD ["python3", "app.py"]
