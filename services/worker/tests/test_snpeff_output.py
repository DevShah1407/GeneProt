import subprocess
from pathlib import Path

import pytest

from geneprot_worker.adapters import run_snpeff


@pytest.mark.parametrize("rows_written", [0, 1, 2])
def test_snpeff_requires_all_input_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rows_written: int
) -> None:
    monkeypatch.setenv("GENEPROT_SNPEFF_JAR", str(tmp_path / "fake.jar"))
    monkeypatch.setenv("GENEPROT_SNPEFF_DATA_DIR", str(tmp_path))
    header = b"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
    records = [b"1\t1\t.\tA\tC\t.\tPASS\t.\n", b"1\t2\t.\tA\tG\t.\tPASS\t.\n"]
    source = tmp_path / "input.vcf"
    source.write_bytes(header + b"".join(records))
    output = tmp_path / "annotated.vcf"

    def mock_run(command, *, stdout, **_kwargs):
        if rows_written:
            stdout.write(header + b"".join(records[:rows_written]))
        return subprocess.CompletedProcess(command, 0, stderr=b"mock SnpEff diagnostic")

    monkeypatch.setattr(subprocess, "run", mock_run)
    if rows_written < len(records):
        with pytest.raises(RuntimeError, match="expected 2 VCF records.*mock SnpEff diagnostic"):
            run_snpeff(source, output)
    else:
        assert run_snpeff(source, output)["database"]
