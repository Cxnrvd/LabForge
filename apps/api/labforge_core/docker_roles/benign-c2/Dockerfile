# Benign C2 stand-in: a tiny Python HTTP server on port 80 that answers every path with the
# same OK body and writes every request to /var/log/c2.log as a real file (not a symlink to
# /dev/stdout like the nginx image). Walkthrough verify can grep the log without hanging.
FROM python:3.12-slim-bookworm

COPY c2_server.py /opt/c2_server.py
RUN mkdir -p /var/log && touch /var/log/c2.log

EXPOSE 80
CMD ["python3", "/opt/c2_server.py"]
