from pathlib import Path
from unittest.mock import patch

from lightnovel_selector.files import file_quick_signature, find_duplicate_files


def test_only_equal_size_candidates_require_content_reads(tmp_path: Path) -> None:
    original = tmp_path / "original.txt"
    copy = tmp_path / "copy.txt"
    similar = tmp_path / "other.txt"
    unique = tmp_path / "unique.txt"
    original.write_bytes(b"novel")
    copy.write_bytes(b"novel")
    similar.write_bytes(b"story")
    unique.write_bytes(b"another novel")

    with patch("lightnovel_selector.files.file_quick_signature", wraps=file_quick_signature) as quick:
        assert find_duplicate_files(iter([original, unique, similar, copy])) == {copy: original}
    assert [call.args[0] for call in quick.call_args_list] == [original, similar, copy]
