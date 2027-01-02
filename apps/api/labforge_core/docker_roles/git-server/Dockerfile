FROM gitea/gitea:1.22.3

LABEL org.opencontainers.image.title="labforge git-server" \
      org.opencontainers.image.description="Gitea, set up with the accounts of a small software team"

COPY entrypoint.sh /usr/local/bin/labforge-entrypoint.sh
RUN chmod +x /usr/local/bin/labforge-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/labforge-entrypoint.sh"]
