import codecs
import zipfile
from pathlib import Path

import pytest

from lightnovel_selector.files import (
    read_epub_cover_bytes,
    read_epub_identity_hint,
    read_identity_hint,
    read_zip_member,
)


def test_epub_manifest_uses_relative_resource_urls(tmp_path: Path) -> None:
    book = tmp_path / "novel.epub"
    with zipfile.ZipFile(book, "w") as archive:
        archive.writestr("META-INF/container.xml", '<container><rootfile full-path="Book/content.opf"/></container>')
        archive.writestr(
            "Book/content.opf",
            """<package><manifest>
            <item id="cover" href="../Images/%E5%B0%81%E9%9D%A2%20A.jpg" properties="cover-image"/>
            <item id="intro" href="Chapter%20One.xhtml#intro" media-type="application/xhtml+xml"/>
            </manifest><spine><itemref idref="intro"/></spine></package>""",
        )
        archive.writestr("Images/封面 A.jpg", b"cover")
        archive.writestr("Book/Chapter One.xhtml", "<p>Story introduction</p>")

    assert read_epub_cover_bytes(book) == b"cover"
    assert read_epub_identity_hint(book) == "Story introduction"


def test_zip_member_prefers_exact_case_and_retains_legacy_fallback(tmp_path: Path) -> None:
    book = tmp_path / "novel.cbz"
    with zipfile.ZipFile(book, "w") as archive:
        archive.writestr("Cover.jpg", b"first")
        archive.writestr("cover.jpg", b"second")
        archive.writestr("Page.jpg", b"third")
    with zipfile.ZipFile(book) as archive:
        assert read_zip_member(archive, "Cover.jpg") == b"first"
        assert read_zip_member(archive, "cover.jpg") == b"second"
        assert read_zip_member(archive, "page.JPG") == b"third"


@pytest.mark.parametrize(
    ("marker", "encoding"),
    [
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
        (codecs.BOM_UTF32_LE, "utf-32-le"),
        (codecs.BOM_UTF32_BE, "utf-32-be"),
    ],
)
def test_marked_unicode_html_hint(tmp_path: Path, marker: bytes, encoding: str) -> None:
    book = tmp_path / "page.html"
    book.write_bytes(marker + "<p>天与海</p>".encode(encoding))
    assert read_identity_hint(book) == "天与海"


def test_utf8_text_hint_tolerates_a_split_final_character(tmp_path: Path) -> None:
    book = tmp_path / "volume.txt"
    book.write_text("章" * 6000, encoding="utf-8")
    hint = read_identity_hint(book)
    assert hint and set(hint) == {"章"}
