# Notovník – domácí archiv not
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 DATA_DIR=/data
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 python3-venv ca-certificates curl fonts-dejavu-core libglib2.0-0 \
      tesseract-ocr tesseract-ocr-ces tesseract-ocr-eng tesseract-ocr-deu \
      # knihovny pro Audiveris (Java s vlastním runtime)
      libasound2t64 libx11-6 libxext6 libxi6 libxrender1 libxtst6 zlib1g libgtk-3-0t64 \
    && rm -rf /var/lib/apt/lists/*

# Audiveris – převod not do MusicXML (OMR)
ARG AUDIVERIS_VERSION=5.11.0
RUN curl -fsSL -o /tmp/audiveris.deb \
      "https://github.com/Audiveris/audiveris/releases/download/${AUDIVERIS_VERSION}/Audiveris-${AUDIVERIS_VERSION}-ubuntu24.04-x86_64.deb" \
    && dpkg-deb -x /tmp/audiveris.deb / && rm /tmp/audiveris.deb \
    && test -x /opt/audiveris/bin/Audiveris

WORKDIR /srv
COPY requirements.txt .
RUN python3 -m venv /venv && /venv/bin/pip install --no-cache-dir -r requirements.txt
COPY app ./app

VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s CMD curl -fs http://localhost:8000/api/me || exit 1
CMD ["/venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
