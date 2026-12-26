FROM bluenviron/mediamtx:1.9.3-ffmpeg

LABEL org.opencontainers.image.title="labforge test-camera" \
      org.opencontainers.image.description="Stand-in for an IP camera: MediaMTX streams a generated test picture with the camera's name and the time over RTSP and HLS"

RUN apk add --no-cache iproute2 font-dejavu curl

COPY mediamtx.yml /mediamtx.yml
COPY entrypoint.sh /usr/local/bin/labforge-entrypoint.sh
RUN chmod +x /usr/local/bin/labforge-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/labforge-entrypoint.sh"]
