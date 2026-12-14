"""Generate Core's Charter client from the pinned contract bundle (First Contact, spec-kitty-charter#768).

Usage:
    python scripts/charter_service/generate_client.py --contract <charter-openapi.yaml> --generator <openapi-generator-cli.jar>

Both inputs are checked against ``src/specify_cli/charter_service/client.lock.yaml`` before anything is generated:
the bundle by SHA-256, the generator jar by the SHA-1 Maven Central publishes. The recipe is the one
spec-kitty-charter's guide gives and its CI proves (docs/guides/generate-a-client.md, Step 4): the enum template's
``_missing_`` method, the normalizer rule and the three options. The output replaces
``src/specify_cli/charter_service/generated/``, which is not committed.

Exit 0 on success, 1 when an input does not match the lock, 2 when the generator could not run.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[2]
PACKAGE_DIR = REPO / "src" / "specify_cli" / "charter_service"
LOCK = PACKAGE_DIR / "client.lock.yaml"
OUTPUT = PACKAGE_DIR / "generated"
ENUM_TEMPLATE = "python/model_enum.mustache"
ENUM_ANCHOR = "        return cls(json.loads(json_str))\n"
ENUM_MISSING = (
    "\n    @classmethod\n"
    "    def _missing_(cls, value):\n"
    '        """A value this client does not know, from a later 0.x minor of the contract."""\n'
    "        return cls.UNKNOWN_DEFAULT_OPEN_API\n"
)


def _digest(path: Path, algorithm: str) -> str:
    h = hashlib.new(algorithm)
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _check(path: Path, algorithm: str, expected: str, what: str) -> None:
    actual = _digest(path, algorithm)
    if actual != expected:
        sys.exit(f"{what} {path} has {algorithm} {actual}; the lock pins {expected}")


def _enum_templates(jar: Path, into: Path) -> None:
    with zipfile.ZipFile(jar) as archive:
        text = archive.read(ENUM_TEMPLATE).decode("utf-8")
    if text.count(ENUM_ANCHOR) != 1:
        sys.exit(f"the generator's {ENUM_TEMPLATE} changed; check it before patching")
    (into / "model_enum.mustache").write_text(text.replace(ENUM_ANCHOR, ENUM_ANCHOR + ENUM_MISSING), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--generator", type=Path, required=True)
    parser.add_argument("--java", default="java")
    args = parser.parse_args()

    lock = YAML(typ="safe").load(LOCK.read_text(encoding="utf-8"))
    generator = lock["generator"]
    _check(args.contract, "sha256", lock["contract"]["bundle_sha256"], "the contract bundle")
    _check(args.generator, "sha1", generator["jar_sha1"], "the generator jar")

    with tempfile.TemporaryDirectory() as work_dir:
        work = Path(work_dir)
        templates = work / "templates"
        templates.mkdir()
        _enum_templates(args.generator, templates)
        command = [
            args.java,
            "-jar",
            str(args.generator),
            "generate",
            "-g",
            "python",
            "-t",
            str(templates),
            "-i",
            str(args.contract),
            "-o",
            str(work / "out"),
            "--package-name",
            generator["package"],
            "--openapi-normalizer",
            generator["normalizer"],
            f"--additional-properties={generator['options']}",
            "--global-property",
            "apiTests=false,modelTests=false,apiDocs=false,modelDocs=false",
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            print(result.stdout[-2000:], result.stderr[-2000:], sep="\n", file=sys.stderr)
            return 2
        generated = work / "out" / Path(*generator["package"].split("."))
        if OUTPUT.exists():
            shutil.rmtree(OUTPUT)
        shutil.copytree(generated, OUTPUT)
    print(f"generated {generator['package']} from contract {lock['contract']['commit'][:12]} into {OUTPUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
