"""The finance files of the ToddyCat lab: nine recent, two old, and only marks that the script knows."""

import base64
import io
import re
import zipfile

from labforge_core.provisioners import harbour_files
from labforge_core.provisioners.role_installers import WINDOWS_INSTALLERS


def _text(name: str, data: bytes) -> bytes:
    if not name.endswith(("docx", "xlsx")):
        return data
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return b"".join(z.read(n) for n in z.namelist())


def test_nine_files_are_recent_and_two_are_old():
    ages = [ago for ago, _ in harbour_files.files().values()]
    # 12 days, a weekend before it, and up to three days until the next refresh stay below 20.
    assert sum(ago + 2 + 3 < 20 for ago in ages) == 9
    assert sum(ago > 300 for ago in ages) == 2


def test_every_mark_is_one_that_the_script_fills_in():
    for name, (_, data) in harbour_files.files().items():
        marks = re.findall(rb"@([A-Z])(\d+)@", name.encode() + _text(name, data))
        assert all(letter in b"DIFMYZ" for letter, _ in marks), name


def test_the_script_carries_the_files():
    assert harbour_files.payload() in WINDOWS_INSTALLERS["harbour-pc"].script
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(harbour_files.payload()))) as z:
        listed = [line.split("|", 1)[1] for line in z.read("ages.txt").decode().split("\r\n")]
        assert sorted(listed + ["ages.txt"]) == sorted(z.namelist())
