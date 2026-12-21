FROM python:3.12-slim

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend ./backend
# The admin page (served by the same app, at /kim/ behind the ATS gateway).
COPY frontend ./frontend

ENV PYTHONUNBUFFERED=1

# Run as an unprivileged user; the app keeps no files on disk.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
USER app

EXPOSE 8890

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8890"]
