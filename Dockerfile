# Scan2CAD Offline Recovery Pipeline - Headless Container
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive

WORKDIR /app

# System dependencies for OpenCASCADE, GL, and building
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libgl1-mesa-glx \
    libglib2.0-0 \
    libxrender1 \
    libxext6 \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install uv package manager
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

# Copy project specification and dependency manifest
COPY pyproject.toml uv.lock ./

# Install dependencies using uv
RUN uv sync --frozen --no-dev

# Copy source code and contracts
COPY scan2cad_recovery/ ./scan2cad_recovery/
COPY contracts/ ./contracts/
COPY web/ ./web/

EXPOSE 8000

# Default entrypoint runs the offline FastAPI Studio server
ENTRYPOINT ["uv", "run", "uvicorn", "scan2cad_recovery.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
