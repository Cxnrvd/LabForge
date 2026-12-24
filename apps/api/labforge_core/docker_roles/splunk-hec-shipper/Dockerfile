FROM alpine:3.20

LABEL org.opencontainers.image.title="labforge splunk-hec-shipper" \
      org.opencontainers.image.description="Tiny log shipper: tails a host log file and posts each line to Splunk HEC"

RUN apk add --no-cache curl bash

COPY ship.sh /ship.sh
RUN chmod +x /ship.sh

ENV SPLUNK_HEC_HOST=splunk-enterprise \
    SPLUNK_HEC_PORT=8088 \
    SPLUNK_HEC_TOKEN=labforge-hec-token \
    SPLUNK_SOURCETYPE=linux_secure \
    SPLUNK_INDEX=main \
    SOURCE_LOG=/host/var/log/auth.log

CMD ["/ship.sh"]
