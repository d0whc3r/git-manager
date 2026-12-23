"""install.sh: a binary lands only when it matches the published checksum."""

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

INSTALLER = Path(__file__).parent.parent / "install.sh"
ASSET = "git-manager-linux-x86_64"
PAYLOAD = b"the binary"
GOOD_SUM = hashlib.sha256(PAYLOAD).hexdigest()

FAKE_UNAME = '#!/bin/sh\n[ "$1" = -s ] && echo Linux || echo x86_64\n'

#: Serves files from $RELEASE and exits like `curl -f` on a missing one.
FAKE_CURL = """#!/bin/sh
file="$RELEASE/${2##*/}"
[ -f "$file" ] || exit 22
if [ "${3:-}" = -o ]; then cat "$file" > "$4"; else cat "$file"; fi
"""


@pytest.fixture
def install(tmp_path):
    """Run install.sh against a fake release, with only the listed tools on PATH."""
    tools, release, bin_dir = (tmp_path / name for name in ("tools", "release", "bin"))
    tools.mkdir()
    release.mkdir()
    for name, script in (("uname", FAKE_UNAME), ("curl", FAKE_CURL)):
        (tools / name).write_text(script)
        (tools / name).chmod(0o755)
    (release / ASSET).write_bytes(PAYLOAD)

    def run(sums, *, hash_tool=True):
        if sums is not None:
            (release / "SHA256SUMS.txt").write_text(sums)
        needed = ["sh", "awk", "cat", "chmod", "mkdir", "mktemp", "mv", "rm"]
        if hash_tool:
            needed.append("sha256sum" if shutil.which("sha256sum") else "shasum")
        for tool in needed:
            (tools / tool).symlink_to(shutil.which(tool))
        env = {"PATH": str(tools), "RELEASE": str(release), "BIN_DIR": str(bin_dir)}
        result = subprocess.run(
            ["/bin/sh", INSTALLER], env=env, capture_output=True, text=True, check=False
        )
        return result, sorted(path.name for path in bin_dir.iterdir())

    return run


def test_a_matching_checksum_installs(install):
    result, installed = install(f"{GOOD_SUM}  {ASSET}\n")
    assert (result.returncode, installed) == (0, ["git-manager"]), result.stderr


@pytest.mark.parametrize(
    ("sums", "hash_tool", "error"),
    [
        (None, True, "download failed"),
        (f"{GOOD_SUM}  another-file\n", True, "no checksum for"),
        (f"{'0' * 64}  {ASSET}\n", True, "checksum mismatch"),
        (f"{GOOD_SUM}  {ASSET}\n", False, "sha256sum or shasum is required"),
    ],
)
def test_an_unverified_binary_is_refused(install, sums, hash_tool, error):
    result, installed = install(sums, hash_tool=hash_tool)
    assert result.returncode == 1
    assert error in result.stderr
    assert installed == []
