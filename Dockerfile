# AgenticX WorkHub on Render (free plan), 10 Dec 2026.
# Step 1 builds the React screens; step 2 runs Django (which also serves those screens).

FROM node:22-slim AS screens
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WORKHUB_SERVER=1 \
    LOG_TO_FILE=False \
    TRUST_X_FORWARDED_FOR=True
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY --from=screens /app/frontend/dist frontend/dist
WORKDIR /app/backend
# collectstatic needs some settings at build time only (the real ones come from Render when it runs)
RUN SECRET_KEY=build-only-not-secret-0123456789abcdefghijklmnopqrstuvwxyz ALLOWED_HOSTS=localhost \
    python manage.py collectstatic --noinput
CMD ["sh", "start.sh"]
