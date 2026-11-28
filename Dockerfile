FROM node:22-slim AS frontend-builder
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py verifier.py github_access.py ./
COPY --from=frontend-builder /ui/dist ./frontend/dist
ENV PYTHONUNBUFFERED=1
CMD ["python3", "app.py"]
