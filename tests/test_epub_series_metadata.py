from pathlib import Path
from zipfile import ZipFile

from lightnovel_selector.files import read_book_identity


def write_epub(path: Path, metadata: str) -> None:
    with ZipFile(path, "w") as archive:
        archive.writestr("META-INF/container.xml", '<container><rootfile full-path="book.opf"/></container>')
        archive.writestr("book.opf", f"<package><metadata><title>Snowfall</title>{metadata}</metadata></package>")


def test_epub3_uses_matching_series_refinements_independent_of_order(tmp_path: Path) -> None:
    book = tmp_path / "novel.epub"
    write_epub(
        book,
        """
        <meta property="group-position" refines="#series">3.0</meta>
        <meta property="belongs-to-collection" id="box">Winter Box</meta>
        <meta property="belongs-to-collection" id="series">Northern Skies</meta>
        <meta property="collection-type" refines="#series">series</meta>
        <meta property="group-position" refines="#box">8</meta>
        <meta property="collection-type" refines="#box">set</meta>
        """,
    )
    identity = read_book_identity(book)
    assert (identity.series_name, identity.volume_number) == ("Northern Skies", 3)


def test_epub3_set_is_not_a_series_and_its_position_is_not_a_volume(tmp_path: Path) -> None:
    book = tmp_path / "novel.epub"
    write_epub(
        book,
        """
        <meta property="belongs-to-collection" id="box">Winter Box</meta>
        <meta property="collection-type" refines="#box">set</meta>
        <meta property="group-position" refines="#box">8</meta>
        """,
    )
    identity = read_book_identity(book)
    assert (identity.series_name, identity.volume_number) == ("Snowfall", None)


def test_epub3_does_not_borrow_a_different_calibre_series_index(tmp_path: Path) -> None:
    book = tmp_path / "Part Vol. 2.epub"
    write_epub(
        book,
        """
        <meta name="calibre:series" content="Other Series"/>
        <meta name="calibre:series_index" content="8"/>
        <meta property="belongs-to-collection" id="series">Northern Skies</meta>
        <meta property="collection-type" refines="#series">series</meta>
        <meta property="group-position" refines="#series">3.5</meta>
        """,
    )
    identity = read_book_identity(book)
    assert (identity.series_name, identity.volume_number) == ("Northern Skies", 2)
