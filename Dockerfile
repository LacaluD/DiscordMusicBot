# 1. Base Image
FROM python:3.12-slim AS builder

# 3. Upgrading all system + external dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    xz-utils \
    libopus0 \
    && apt-get purge -y --auto-remove -o APT::AutoRemove::RecommendsImportant=false \
    && rm -rf /var/lib/apt/lists/*

# 3. Download ffmpeg and clean after
RUN curl -L https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-06-10-17-02/ffmpeg-n8.1.1-11-ge4c7fbf6c0-linux64-gpl-8.1.tar.xz \
    -o /tmp/ffmpeg.tar.xz && \
    tar -xJ -C /tmp -f /tmp/ffmpeg.tar.xz && \
    mv /tmp/ffmpeg-n8.1.1-11-ge4c7fbf6c0-linux64-gpl-8.1/bin/ffmpeg /usr/local/bin/ffmpeg && \
    chmod +x /usr/local/bin/ffmpeg && \
    rm -rf /tmp/ffmpeg.tar.xz /tmp/ffmpeg-n8.1.1-11-ge4c7fbf6c0-linux64-gpl-8.1


# 4. Setting workdir
WORKDIR /app

# 5. Copying requirements.txt
COPY requirements.txt .

# 6. Update pip and Install requirements with /install prefix
RUN pip install --upgrade pip \
    && pip install --no-cache-dir --prefix=/install -r requirements.txt


# Runner
FROM python:3.12-slim AS runner

# 1. Upgrading all system + external dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    libopus0 \
    && rm -rf /var/lib/apt/lists/*

# 2. Copy already built dependencies from builder
COPY --from=builder /install /usr/local

# 3. Coping ffmpeg binary file from builder stage
COPY --from=builder /usr/local/bin/ffmpeg /usr/local/bin/ffmpeg

# 4. Copying codebase
COPY . /app

# 5. Setting workdir
WORKDIR /app

# 6. Creating non-root user
RUN useradd -m appuser && \
    chown -R appuser:appuser /app && \
    mkdir -p /home/appuser/.cache/yt-dlp && \
    chown -R appuser:appuser /home/appuser/.cache

# 7. Starting container as non-root user
USER appuser

# 8. Clearing Python cache and compiled files
RUN find . -depth -type d -name "__pycache__" -exec rm -rf {} \; \
    && find . -type f -name "*.pyc" -delete

# 9. CMD to run
CMD [ "python", "main.py"]
