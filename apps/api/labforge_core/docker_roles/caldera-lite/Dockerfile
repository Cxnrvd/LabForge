# Lighter Caldera: source build with only the `access` and `sandcat` plugins, so first
# boot does not compile the full stockpile/atomic/training tree (ten plus minutes on a
# fast box, sometimes thirty on a constrained one). What this image gives up: the
# built-in adversary profiles and ability library, the training walkthroughs, and the
# Atomic Red Team tests. Agents still enrol and operations still run; you write the
# abilities, or copy them in at runtime.
FROM python:3.12-slim-bookworm

ARG CALDERA_REF=5.0.0

RUN apt-get update \
    && apt-get install -y --no-install-recommends git golang-go ca-certificates build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt
# manx is required even when we trim the plugin list: caldera's core `contact_tcp.py`
# imports `plugins.manx.app.c_session` unconditionally, so a container without manx
# crash-loops at startup with ModuleNotFoundError. We still skip stockpile/atomic/
# training/emu/mock/caltack — those are the slow compile.
RUN git clone --depth 1 --branch ${CALDERA_REF} https://github.com/mitre/caldera.git \
    && cd caldera \
    && git submodule update --init --depth 1 plugins/access plugins/sandcat plugins/manx

WORKDIR /opt/caldera
RUN pip install --no-cache-dir -r requirements.txt

# Strip the plugin list in the shipped default.yml to just the three plugins whose
# submodules we fetched. server.py reads this at first boot and skips any plugin that
# is not listed, so stockpile, atomic, training, emu, mock and caltack never compile.
RUN python3 -c "import yaml, pathlib; p=pathlib.Path('conf/default.yml'); d=yaml.safe_load(p.read_text()); d['plugins']=['access','sandcat','manx']; p.write_text(yaml.safe_dump(d))"

EXPOSE 8888
CMD ["python3", "server.py", "--insecure", "--fresh"]
