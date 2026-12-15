# Build from repository root:
#   docker build -f pc-bridge/Dockerfile -t sc-bridge:latest .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SC_CONTRACT_DIR=/app/shared/contract \
    PYTHONPATH=/app/pc-bridge

WORKDIR /app

COPY pc-bridge/requirements.txt /app/pc-bridge/requirements.txt
RUN pip install --no-cache-dir -r /app/pc-bridge/requirements.txt

COPY proto /app/proto
COPY shared/contract /app/shared/contract
COPY pc-bridge /app/pc-bridge

RUN python /app/pc-bridge/scripts/generate_proto.py && \
    pip install --no-cache-dir --no-deps /app/pc-bridge

ENTRYPOINT ["python", "-m", "sc_bridge.cli"]
CMD ["--mock"]
