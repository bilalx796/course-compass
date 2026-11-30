FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv/backend

COPY . .
RUN pip install . \
    && chmod +x start.sh \
    && useradd --system --no-create-home compass

USER compass
EXPOSE 8000
CMD ["./start.sh"]
