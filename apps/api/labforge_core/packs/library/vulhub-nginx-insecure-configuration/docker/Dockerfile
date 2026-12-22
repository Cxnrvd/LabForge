# Vulhub nginx/insecure-configuration (MIT, (c) phith0n): the pinned image plus the files its compose file mounted.
FROM vulhub/nginx@sha256:724aaf6576b38998fc3cb942561ee9860dda585be6f3527b214fe5ad182bba17
COPY files/0-configuration /etc/nginx/conf.d
COPY files/1-files /home/
COPY files/2-www /usr/share/nginx/html/
