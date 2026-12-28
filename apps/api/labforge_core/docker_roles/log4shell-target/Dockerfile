# CVE-2021-44228 (Log4Shell) lab target. Intentionally vulnerable: do not
# reuse this image or Log4j version outside an isolated LabForge lab network.
#
# The JDK is downloaded from Adoptium's own release archive and pinned to
# 8u181 (before the 8u191 change that disabled remote JNDI class loading by
# default, which would otherwise make the lab inert). It is fetched as a
# tarball rather than a guessed base-image tag, matching the same pinned
# build the cve-2021-44228 Vulnerability Pack uses (packs/library/cve-2021-44228),
# so both providers run the same, real target.
#
# --platform=linux/amd64 pins the build (and runtime) to amd64 so Apple Silicon
# hosts fetch the x64 JDK and run it through Docker Desktop's Rosetta layer
# rather than attempting to execute an x64 javac under an arm64 interpreter.
FROM --platform=linux/amd64 debian:bookworm-slim

LABEL org.opencontainers.image.title="labforge log4shell-target" \
      org.opencontainers.image.description="CVE-2021-44228 vulnerable Log4j 2.14.1 target, lab use only"

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends wget unzip ca-certificates \
    && rm -rf /var/lib/apt/lists/*

ENV JDK_URL=https://github.com/AdoptOpenJDK/openjdk8-binaries/releases/download/jdk8u181-b13/OpenJDK8U-jdk_x64_linux_hotspot_8u181b13.tar.gz
RUN mkdir -p /opt/jdk8u181 \
    && wget "${JDK_URL}" -O /tmp/jdk8u181.tar.gz \
    && tar -xzf /tmp/jdk8u181.tar.gz -C /opt/jdk8u181 --strip-components=2 \
    && test -x /opt/jdk8u181/bin/javac \
    && rm -f /tmp/jdk8u181.tar.gz
ENV JAVA_HOME=/opt/jdk8u181
ENV PATH="${JAVA_HOME}/bin:${PATH}"

RUN useradd -m -s /usr/sbin/nologin log4shell
WORKDIR /opt/log4shell

# Pin to the Log4j build Log4Shell was disclosed against.
# Apache's archive sometimes refuses connections, so ask again, then take the same two files from
# Google's copy of Maven Central.
RUN set -e; \
    for i in 1 2 3; do \
      wget -nv -T 30 -t 2 https://archive.apache.org/dist/logging/log4j/2.14.1/apache-log4j-2.14.1-bin.zip -O log4j.zip \
        && echo "dc0d6d74b8fb95ffe754f39e98f84a6f59ff67633f2ac94dacfc4c924df848c9  log4j.zip" | sha256sum -c \
        && break; \
      rm -f log4j.zip; sleep 10; \
    done; \
    if [ -f log4j.zip ]; then \
      unzip -q -j log4j.zip '*/log4j-core-2.14.1.jar' '*/log4j-api-2.14.1.jar'; rm log4j.zip; \
    else \
      for f in core api; do \
        wget -nv -T 30 -t 5 --retry-on-http-error=429,503 https://maven-central.storage-download.googleapis.com/maven2/org/apache/logging/log4j/log4j-$f/2.14.1/log4j-$f-2.14.1.jar; \
      done; \
      echo "ade7402a70667a727635d5c4c29495f4ff96f061f12539763f6f123973b465b0  log4j-core-2.14.1.jar" | sha256sum -c; \
      echo "8caf58db006c609949a0068110395a33067a2bad707c3da35e959c0473f9a916  log4j-api-2.14.1.jar" | sha256sum -c; \
    fi

COPY VulnApp.java .
RUN javac -cp "log4j-core-2.14.1.jar:log4j-api-2.14.1.jar" VulnApp.java \
    && chown -R log4shell:log4shell /opt/log4shell /opt/jdk8u181

USER log4shell
EXPOSE 8080
HEALTHCHECK --interval=5s --retries=30 --start-period=15s \
    CMD ["bash", "-c", "exec 3<>/dev/tcp/127.0.0.1/8080 && exec 3<&-"]
CMD ["java", "-cp", ".:log4j-core-2.14.1.jar:log4j-api-2.14.1.jar", "VulnApp"]
