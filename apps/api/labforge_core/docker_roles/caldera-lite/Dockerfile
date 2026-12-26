# Lighter Caldera: source build with only the `access` and `sandcat` plugins, so first
# boot does not compile the full stockpile/atomic/training tree (ten plus minutes on a
# fast box, sometimes thirty on a constrained one). What this image gives up: the
# built-in adversary profiles and ability library, the training walkthroughs, and the
# Atomic Red Team tests. Agents still enrol and operations still run; you write the
# abilities, or copy them in at runtime.
FROM python:3.12-slim-bookworm

ARG CALDERA_REF=5.0.0

RUN apt-get update \
    && apt-get install -y --no-install-recommends git curl golang-go ca-certificates build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt
# Caldera's app_svc.load_plugins aborts the server start with
# "Problem locating the <name> plugin. Ensure code base was cloned recursively"
# the first time any plugin in default.yml does not exist on disk, even if we
# would have skipped compiling it. Rather than keep chasing (manx, then
# gameboard, then the next one...), fetch every plugin submodule shallowly.
# The "lite" in the name is still earned by trimming the active plugin list
# below: only access+sandcat+manx are loaded, so stockpile/atomic/training/
# emu/caltack never compile. The extra plugin checkouts add disk but no
# first-boot time.
RUN git clone --depth 1 --branch ${CALDERA_REF} https://github.com/mitre/caldera.git \
    && cd caldera \
    && git submodule update --init --depth 1 --recommend-shallow

WORKDIR /opt/caldera
# Caldera pins aiohttp 3.9.3 but not yarl, which aiohttp uses for addresses. Newer yarl refuses
# any host with a port in it, and then every page answers 500. 1.9.4 is from the same time.
RUN pip install --no-cache-dir -r requirements.txt yarl==1.9.4

# Caldera 5.x serves its UI from plugins/magma/dist, which only exists after a
# vite build of the magma Vue frontend. The source clone does not contain it,
# so rest_api.add_static('/assets', 'plugins/magma/dist/assets/') crashes at
# startup. Install node for one layer, run npm ci + npm run build inside
# plugins/magma, then purge node so the final image does not carry it. The
# npm cache goes in /root/.npm; wipe that too.
RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs npm \
    && rm -rf /var/lib/apt/lists/* \
    && cd plugins/magma \
    && npm ci \
    && npm run build \
    && cd /opt/caldera \
    && apt-get purge -y nodejs npm \
    && apt-get autoremove -y \
    && rm -rf /root/.npm /var/cache/apt

# Trim the active plugin list in the shipped default.yml to just the three
# plugins we want running. app_svc still walks every entry in `plugins:` at
# startup and requires each referenced directory to exist (which the clone
# above guarantees), then only INITIALISES the ones listed here. So the
# directories stay on disk but stockpile, atomic, training, emu, mock,
# caltack, gameboard, etc. never load.
RUN python3 -c "import yaml, pathlib; p=pathlib.Path('conf/default.yml'); d=yaml.safe_load(p.read_text()); d['plugins']=['access','sandcat','manx']; p.write_text(yaml.safe_dump(d))"

EXPOSE 8888
# No --insecure: that flag uses conf/default.yml, where the passwords are admin/admin and the
# API keys are public. Without it, first boot writes conf/local.yml with random ones.
CMD ["python3", "server.py", "--fresh"]
