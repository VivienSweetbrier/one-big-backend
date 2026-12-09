# One Big Backend — Module 1 (scheduling), production image.
# Build from the repository root so bayesian_queue.py is in context:
#   docker build -f obb-scheduling/Dockerfile -t obb-scheduling .
FROM python:3.12-slim

WORKDIR /srv/obb

COPY obb-scheduling/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bayesian_queue.py .
COPY obb_security.py obb_api.py ./
COPY obb-scheduling/app.py obb-scheduling/db.py ./
COPY obb-scheduling/templates/ ./templates/
COPY obb-scheduling/static/ ./static/

# Fly.io injects PORT; SQLite lives on the mounted /data volume.
ENV PORT=5057 \
    OBB_DB=/data/obb.db \
    OBB_COOKIE_SECURE=1

EXPOSE 5057
VOLUME /data

# DB schema is created idempotently at app import; seed demo data only
# explicitly: docker run ... python seed.py
CMD ["sh", "-c", "exec gunicorn --workers 2 --bind 0.0.0.0:${PORT} app:app"]
