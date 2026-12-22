"""Runtime configuration loaded from environment."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def default_data_dir() -> Path:
    """The heavy-data root: images the user placed by hand, workspaces when the user opts in,
    and caches. Visible folder in the home directory so the user can find it.

    Override with ``LABFORGE_DATA_DIR`` (for example ``D:\\LabForge`` to keep everything heavy
    on a larger drive). The folder is created lazily on first use.
    """
    return Path.home() / "LabForge"


def default_workspace_root() -> Path:
    """Where lab folders go when LABFORGE_WORKSPACE_ROOT is not set.

    In a source checkout that is ``<repo>/.labforge/workspaces``, so labs are built on the same
    drive as the code (and, usually, Docker). A plain install falls back to ``~/.labforge``.
    The folders are small; the big consumers are Docker images and Windows disks, measured
    separately (see services/hostmetrics.storage).
    """
    repo = Path(__file__).resolve().parents[3]
    if (repo / ".git").exists() and (repo / "packages" / "schema").exists():
        return repo / ".labforge" / "workspaces"
    return Path.home() / ".labforge" / "workspaces"


def default_images_dir() -> Path:
    """User-placed bootable media root: ISOs, Vagrant boxes, OVAs, saved Docker images.

    Subfolders are isos/, vagrant-boxes/, vmware/, virtualbox/, vulnhub/, docker/. Created on
    first access by ``services/local_images.py``.
    """
    return default_data_dir() / "images"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LABFORGE_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./labforge.db"
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # Host names the API answers to. Anything else (for example a hostile web page that
    # re-points its own domain at 127.0.0.1, "DNS rebinding") gets a 400.
    # Set LABFORGE_ALLOWED_HOSTS='["api","localhost"]' when the API is reached by another name.
    allowed_hosts: list[str] = ["127.0.0.1", "localhost", "::1", "testserver"]

    nvd_api_base: str = "https://services.nvd.nist.gov/rest/json/cves/2.0"
    nvd_api_key: str | None = None
    nvd_timeout_seconds: float = 10.0

    # Shared bearer token. When unset, write endpoints accept all callers
    # (preserves the open-by-default dev experience). When set, the agent and
    # the web client must send `Authorization: Bearer <token>` on writes.
    agent_token: str | None = None

    templates_dir: Path = Path(__file__).parents[3] / "packages" / "schema" / "templates"
    jinja_dir: Path = Path(__file__).parent / "templates"

    # Extra Vulnerability Pack folders (each holding <id>/pack.yaml), after the bundled library.
    # LABFORGE_PACK_DIRS='["/srv/labforge/packs"]'
    pack_dirs: list[Path] = []
    # Extra Atomic test folders (each holding <technique>/<technique>.yaml, the Atomic Red Team
    # layout), after the bundled tests. LABFORGE_ATOMIC_DIRS='["/srv/atomic-red-team/atomics"]'
    atomic_dirs: list[Path] = []
    # Folders holding role folders (role.yaml plus install.sh). The first one receives new roles.
    # Default: a "roles" folder next to the workspace folder.
    role_dirs: list[Path] = []
    # Extra scenario folders (each holding <id>.yaml), after the bundled scenarios/library.
    scenario_dirs: list[Path] = []
    # Local copy of every pinned pack artifact (see packs/artifacts.py). Builds read from here
    # first, so a lab whose artifacts are mirrored builds with no internet at all.
    artifact_mirror_dir: Path = Field(default_factory=lambda: default_workspace_root().parent / "mirror")

    # Where the API extracts lab bundles and runs `vagrant up` for the
    # in-app Build Lab flow. Same default as the agent CLI so workspaces
    # show up consistently regardless of who triggered the build.
    workspace_root: Path = Field(default_factory=lambda: default_workspace_root())

    # One parent for everything heavy on disk: images the user placed, future dockur ISO caches,
    # future snapshot stores. Defaults to ``~/LabForge``; set ``LABFORGE_DATA_DIR=D:\\LabForge``
    # (for example) to keep everything on another drive. Sub-paths resolve under this.
    data_dir: Path = Field(default_factory=lambda: default_data_dir())
    # User-placed bootable media. If ``LABFORGE_IMAGES_DIR`` is unset, resolves to
    # ``<data_dir>/images`` (so changing LABFORGE_DATA_DIR also moves the image library).
    images_dir: Path = Field(default_factory=lambda: default_images_dir())

    @model_validator(mode="after")
    def _derive_images_dir_from_data_dir(self) -> Settings:
        # If the caller did not set images_dir explicitly (neither the LABFORGE_IMAGES_DIR env
        # var nor a direct kwarg), keep it rooted under the resolved data_dir so a
        # LABFORGE_DATA_DIR override moves the image library with it. pydantic resolves
        # default_factory before env values of other fields are applied, so without this
        # LABFORGE_DATA_DIR alone would never reach images_dir.
        if "images_dir" not in self.model_fields_set and "LABFORGE_IMAGES_DIR" not in os.environ:
            self.images_dir = self.data_dir / "images"
        return self

    # Vagrant box handling. ``box_overrides`` maps an OS id to a box name, e.g.
    # LABFORGE_BOX_OVERRIDES='{"windows_10": "myorg/win10-lab"}'. With
    # ``verify_boxes`` on, a build checks the box exists for the provider and native host architecture
    # (already downloaded, or listed on Vagrant Cloud) before it starts.
    box_overrides: dict[str, str] = {}
    verify_boxes: bool = True


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
