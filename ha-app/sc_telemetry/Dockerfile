ARG BUILD_FROM="ghcr.io/home-assistant/amd64-base-python:3.12-alpine3.20"
FROM ${BUILD_FROM}

WORKDIR /opt/sc_telemetry

COPY requirements.txt ./
RUN pip3 install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY rootfs/ /

RUN addgroup -S sc_telemetry \
    && adduser -S -G sc_telemetry -H -s /sbin/nologin sc_telemetry \
    && chown -R sc_telemetry:sc_telemetry /opt/sc_telemetry \
    && sed -i 's/\r$//' \
    /etc/s6-overlay/s6-rc.d/sc-telemetry/type \
    /etc/s6-overlay/s6-rc.d/sc-telemetry/run \
    /etc/s6-overlay/s6-rc.d/sc-telemetry/finish \
    && chmod a+x \
    /etc/s6-overlay/s6-rc.d/sc-telemetry/run \
    /etc/s6-overlay/s6-rc.d/sc-telemetry/finish

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/sc_telemetry \
    SC_WS_PORT=8765 \
    SC_INGRESS_PORT=8099

EXPOSE 8765 8099
