# 1. Base Image
FROM python:3.12-slim

# 2. Working Dir
WORKDIR /app

# 3. Updating and upgrading all system dependencies (ffmpeg)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libopus0 \
    && apt-get purge -y --auto-remove -o APT::AutoRemove::RecommendsImportant=false \
    && rm -rf /var/lib/apt/lists/*

# 4. Installing neccessesary packages (NodeJs)
# Probably no need for now

# 5. Copying requirements.txt
COPY requirements.txt .

# 6. Update pip and Install requirements
RUN pip install --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# 7. COPY project
COPY . .

# 8. Clearing Python cache and compiled files
RUN find . -type d -name "__pycache__" -exec rm -rf {} + \
    && find . -type f -name "*.pyc" -delete

# 9. CMD to run
CMD [ "python", "main.py"]