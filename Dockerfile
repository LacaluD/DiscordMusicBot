# 1. Base Image
FROM python:3.12-slim

# 2. Working Dir
WORKDIR /app

# 3. Updating and upgrading all system dependencies (ffmpeg)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libopus0 libopus-dev \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# 4. Installing neccessesary packages (NodeJs)

# 5. Copying requirements.txt
COPY requirements.txt .

# 6. Update pip to save from CVE-2025-8869
RUN pip install --upgrade pip

# 7. Installing requirements
RUN pip install --no-cache-dir -r requirements.txt

# 8. COPY project
COPY . .

# 9. CMD to run
CMD [ "python", "main.py"]