FROM debian:bookworm-slim

LABEL org.opencontainers.image.title="labforge openplc" \
      org.opencontainers.image.description="OpenPLC Runtime v3 built from its own source, with a boiler, a conveyor and a substation program compiled in"

ARG OPENPLC_COMMIT=b5d41356dab4aeadca0dd7ca64ba542f870b595d

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       build-essential pkg-config bison flex autoconf automake libtool \
       python3 python3-venv sqlite3 curl ca-certificates iproute2 \
    && rm -rf /var/lib/apt/lists/*

# The same steps as the project's own installer, without DNP3 (a long build this lab does not use)
# and without the 1 GB swap file the installer makes for it.
RUN mkdir /workdir \
    && curl -fsSL "https://github.com/thiagoralves/OpenPLC_v3/archive/${OPENPLC_COMMIT}.tar.gz" \
       | tar xz --strip-components=1 -C /workdir \
    && cd /workdir \
    && python3 -m venv .venv \
    && .venv/bin/pip install --no-cache-dir flask==2.3.3 werkzeug==2.3.7 flask-login==0.6.2 pyserial \
       pymodbus==2.5.3 flask_jwt_extended flask_sqlalchemy python-dotenv \
    && (cd utils/matiec_src && autoreconf -i && ./configure && make -j"$(nproc)" && cp iec2c ../../webserver/) \
    && g++ utils/st_optimizer_src/st_optimizer.cpp -o webserver/st_optimizer \
    && g++ -std=c++11 utils/glue_generator_src/glue_generator.cpp -o webserver/core/glue_generator \
    && (cd utils/libmodbus_src && ./autogen.sh && ./configure && make install && ldconfig) \
    && (cd utils/snap7_src/build/linux && make clean && make install) \
    && mv webserver/core/dnp3.cpp webserver/core/dnp3.disabled \
    && mv webserver/core/dnp3_dummy.disabled webserver/core/dnp3_dummy.cpp \
    && sed -i 's/ -lasiodnp3 -lasiopal -lopendnp3 -lopenpal//g' webserver/scripts/compile_program.sh \
    && echo > webserver/scripts/ethercat \
    && (cd webserver/scripts && ./change_hardware_layer.sh blank_linux)

# The runtime hands each new connection to its thread in a variable that the next connection
# overwrites, so of two that come at once one was never answered. Give each its own copy.
RUN cd /workdir/webserver/core \
    && sed -i -e 's/int arguments\[2\];/int *arguments = new int[2];/' \
              -e 's/int protocol_type = args\[1\];/&\n    delete[] args;/' server.cpp \
    && grep -q 'new int\[2\]' server.cpp && grep -q 'delete\[\] args' server.cpp

COPY boiler.st conveyor.st substation.st /workdir/webserver/st_files/
COPY entrypoint.sh /usr/local/bin/labforge-entrypoint.sh

RUN chmod +x /usr/local/bin/labforge-entrypoint.sh \
    && cd /workdir/webserver/scripts \
    && for p in boiler conveyor substation; do \
         ./compile_program.sh "$p.st" && mv ../core/openplc "../core/openplc-$p" || exit 1; \
       done

ENTRYPOINT ["/usr/local/bin/labforge-entrypoint.sh"]
