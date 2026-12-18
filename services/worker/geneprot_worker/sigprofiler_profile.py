"""Fail-closed identity gate for the isolated, versioned SigProfiler profile."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

from geneprot.scientific_assets import require_local_file
from geneprot.scientific_profiles import SIGPROFILER_COMMIT, SIGPROFILER_PACKAGE_VERSION

CORRECTED_GRCH38_MD5 = {
    "1": "570ba2c0c11b999a906abd4f854a38be",
    "2": "9abc7b182edb5395e94dca82404f3a4c",
    "3": "8b01b1506b08ac747469fc988cdba191",
    "4": "18b339950998a1559e1f4c585dceb156",
    "5": "ae5e64898b17f00baaa91e97e2ce4315",
    "6": "b3d213a25e91dfd506e5fffdb3b3d212",
    "7": "9dab1905ed72ddcc05dcc7caf8688a2a",
    "8": "e69712ed6e176db3fe81dff629e57d33",
    "9": "0895960e429ed6f7a4099611d9c2b2e2",
    "10": "8a3eef6aaf00bbd3a9622653a0ac42aa",
    "11": "a5c157f9213e5960e7f28b67124060d7",
    "12": "3071646436ace3ef8d90dd26d2cc3cdc",
    "13": "b9bb76005849a9d2c87947a13c0cb16c",
    "14": "820318c102f652f44a2dbe8cf65a4ae5",
    "15": "6ff03e9753f7164e0ff85cf9028621e5",
    "16": "56ebeb7b0821d502c552d726b47d14cb",
    "17": "aa2b97c5d3526cbc611b0529cdbdefcd",
    "18": "64573778d05a519104be30c39dba4c25",
    "19": "b041f4788bed2158175dc32e227423d4",
    "20": "437236e20d9703ed3ba8ad891fcc8d6b",
    "21": "5f0131ab127a29b05591dfc609c04c3f",
    "22": "db8fde6c083d07ac2ff0d912feca0971",
    "X": "dfdc9ff27650a8986a9cc7f057fdc4fe",
    "Y": "14b265af3813f97ed662ce6a073173da",
    "MT": "09d22623b7b11e6df3a06b01c3b5ba2f",
}


def configured_assets() -> tuple[Path, Path]:
    python = Path(
        os.getenv("GENEPROT_SIGPROFILER_EDCCBEA6_PYTHON")
        or "runtime/science/venvs/sigprofiler-edccbea6/bin/python"
    ).absolute()
    root = Path(
        os.getenv("GENEPROT_SIGPROFILER_EDCCBEA6_REFERENCE_ROOT")
        or "runtime/science/sigprofiler/official-1.3.6"
    ).resolve()
    return python, root


def verify_assets(python: Path, root: Path) -> dict[str, object]:
    if not python.is_file() or not root.is_dir():
        raise RuntimeError("isolated SigProfiler interpreter or GRCh38 reference root is missing")
    require_local_file(python)
    identity_script = (
        "import importlib.metadata as m,json; "
        "d=m.distribution('SigProfilerMatrixGenerator'); "
        "from SigProfilerMatrixGenerator.scripts.reference_genome_manager import CHECKSUMS; "
        "print(json.dumps({'version':d.version,"
        "'direct_url':json.loads(d.read_text('direct_url.json') or '{}'),"
        "'checksums':CHECKSUMS['GRCh38']}))"
    )
    identity = subprocess.run(
        [str(python), "-c", identity_script],
        env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    package = json.loads(identity.stdout.strip().splitlines()[-1])
    if package["version"] != SIGPROFILER_PACKAGE_VERSION:
        raise RuntimeError(
            "isolated SigProfiler package version differs from pinned development commit"
        )
    if package["direct_url"].get("vcs_info", {}).get("commit_id") != SIGPROFILER_COMMIT:
        raise RuntimeError(
            "isolated SigProfiler source commit differs from pinned development commit"
        )
    if package["checksums"] != CORRECTED_GRCH38_MD5:
        raise RuntimeError("isolated SigProfiler corrected-GRCh38 checksum table differs from pin")
    paths = {chrom: root / "tsb" / "GRCh38" / f"{chrom}.txt" for chrom in CORRECTED_GRCH38_MD5}
    for chrom, path in paths.items():
        try:
            require_local_file(path)
        except FileNotFoundError as error:
            raise RuntimeError(f"verified GRCh38 chromosome asset missing: {chrom}") from error
    actual: dict[str, str] = {}
    for chrom, expected in CORRECTED_GRCH38_MD5.items():
        digest = hashlib.md5()
        with paths[chrom].open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        actual[chrom] = digest.hexdigest()
        if actual[chrom] != expected:
            raise RuntimeError(f"verified GRCh38 chromosome checksum mismatch: {chrom}")
    return {
        "package_version": package["version"],
        "upstream_commit": SIGPROFILER_COMMIT,
        "reference_table": "CHECKSUMS[GRCh38] at pinned commit",
        "reference_chromosome_md5": actual,
        "reference_checksum_verified": True,
    }
