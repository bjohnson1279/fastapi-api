FROM python:3.13-slim AS base

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt

# Copy source code
COPY . .

# Target: AWS Lambda Container Image (build with: docker build --target lambda .)
FROM base AS lambda
RUN --mount=type=cache,target=/root/.cache/pip pip install awslambdaric
ENV RUNTIME_MODE=lambda
ENV ENABLE_BACKGROUND_JOBS=false
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["app.lambda_handler.handler"]

# Default target (last stage): Single-server / Docker container mode
FROM base AS server
ENV RUNTIME_MODE=server
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
