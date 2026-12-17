import io
import zipfile

import pytest

from pipeline import download


def make_zip(text: str, name: str, encoding="utf-8") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, text.encode(encoding))
    return buf.getvalue()


def book_text(title, author, n_words, lang="English"):
    body = " ".join(["whale"] * n_words)
    return (f"The Project Gutenberg eBook of {title}\n\nTitle: {title}\n   second line\n\n"
            f"Author: {author}\n\nLanguage: {lang}\n\n"
            f"*** START OF THE PROJECT GUTENBERG EBOOK {title.upper()} ***\n{body}\n"
            f"*** END OF THE PROJECT GUTENBERG EBOOK ***\nlicence text\n")


PAGE1 = """<html><a href="http://aleph.gutenberg.org/1/10/10.zip">x</a>
<a href="http://aleph.gutenberg.org/1/10/10-0.zip">x</a>
<a href="http://aleph.gutenberg.org/1/11/11-8.zip">x</a>
<a href="http://aleph.gutenberg.org/1/2/12/12.zip">x</a>
<a href="http://aleph.gutenberg.org/1/3/13/13.zip">x</a>
<a href="harvest?offset=4&amp;filetypes[]=txt&amp;langs[]=en">Next Page</a></html>"""
PAGE2 = """<html><a href="http://aleph.gutenberg.org/1/4/14/14-0.zip">x</a></html>"""


def test_parse_harvest_page_prefers_utf8_and_finds_next():
    links, nxt = download.parse_harvest_page(PAGE1, "https://www.gutenberg.org/robot/harvest?x")
    assert links[10].endswith("10-0.zip") and links[11].endswith("11-8.zip")
    assert set(links) == {10, 11, 12, 13}
    assert nxt == "https://www.gutenberg.org/robot/harvest?offset=4&filetypes[]=txt&langs[]=en"


def test_header_and_strip():
    t = book_text("Moby Dick", "Herman Melville", 5).encode()
    meta = download.parse_header(t)
    assert meta == {"Title": "Moby Dick second line", "Author": "Herman Melville", "Language": "English"}
    body = download.strip_gutenberg(t)
    assert body.startswith(b"whale") and b"licence" not in body


def test_latin1_archive_is_converted():
    z = make_zip("Title: Café\n", "11-8.txt", encoding="latin-1")
    assert download.unzip_text(z, latin1=True).decode("utf-8") == "Title: Café\n"


def test_main_end_to_end(monkeypatch, tmp_path):
    files = {
        "https://www.gutenberg.org/robot/harvest?filetypes[]=txt&langs[]=en": PAGE1.encode(),
        "https://www.gutenberg.org/robot/harvest?offset=4&filetypes[]=txt&langs[]=en": PAGE2.encode(),
        "http://aleph.gutenberg.org/1/10/10-0.zip": make_zip(book_text("Ten", "A", 12000), "10-0.txt"),
        "http://aleph.gutenberg.org/1/11/11-8.zip": make_zip(book_text("Eleven", "B", 50), "11-8.txt", "latin-1"),
        "http://aleph.gutenberg.org/1/2/12/12.zip": make_zip(book_text("Twelve", "C", 11000, "French"), "12.txt"),
        "http://aleph.gutenberg.org/1/4/14/14-0.zip": make_zip(book_text("Fourteen", "D", 10500), "14-0.txt"),
    }
    calls = []

    def fake_get(url, timeout=60, retries=5):
        calls.append(url)
        if url in files:
            return files[url]
        raise download.urllib.error.HTTPError(url, 503, "Service Unavailable", {}, None)

    for name in ("BOOKS_DIR", "CATALOG_DIR", "BOOKS_CSV"):
        monkeypatch.setattr(download, name, tmp_path / {"BOOKS_DIR": "books", "CATALOG_DIR": "cat",
                                                         "BOOKS_CSV": "books.csv"}[name])
    monkeypatch.setattr(download, "http_get", fake_get)
    download.main(["--target", "2", "--delay", "0", "--workers", "2"])
    kept = sorted(p.stem for p in (tmp_path / "books").glob("*.txt"))
    assert kept == ["10", "14"]
    rows = (tmp_path / "books.csv").read_text().splitlines()
    assert rows[1].startswith("10,Ten second line,A,") and len(rows) == 3
    assert (tmp_path / "cat" / "rejected.txt").read_text().split() == ["11", "12"]
    calls.clear()
    download.main(["--target", "2", "--delay", "0"])
    assert not any(u.endswith(".zip") for u in calls)


def test_http_get_retries_then_raises(monkeypatch):
    n = {"k": 0}

    def boom(req, timeout):
        n["k"] += 1
        raise download.urllib.error.HTTPError(req.full_url, 503, "x", {}, None)

    monkeypatch.setattr(download.urllib.request, "urlopen", boom)
    monkeypatch.setattr(download.time, "sleep", lambda s: None)
    with pytest.raises(download.urllib.error.HTTPError):
        download.http_get("http://example.org", retries=3)
    assert n["k"] == 3


def test_catalog_author_and_title():
    a = download.catalog_author
    assert a("Melville, Herman, 1819-1891") == "Herman Melville"
    assert a("Doyle, Arthur Conan, Sir, 1859-1930") == "Arthur Conan Doyle"
    assert a("Homer, 751? BCE-651? BCE; Butler, Samuel, 1835-1902 [Translator]") == "Homer"
    assert a("Lamb, Charles, 1775-1834; Lamb, Mary, 1764-1847") == "Charles Lamb; Mary Lamb"
    assert a("Smith, John [Editor]") == "John Smith"
    assert a("") == "" and a("Anonymous") == "Anonymous"
    t = download.catalog_title
    assert t("Ivanhoe\nA Romance") == "Ivanhoe: A Romance"
    assert t("The Complete Works\r\nof William Shakespeare") == "The Complete Works of William Shakespeare"


def test_metadata_only_prefers_catalog(monkeypatch, tmp_path):
    books, cat = tmp_path / "books", tmp_path / "cat"
    books.mkdir(); cat.mkdir()
    for i in (15, 20):
        (books / f"{i}.txt").write_text("whale " * 10)
    (cat / "pg_catalog.csv").write_text(
        "Text#,Type,Issued,Title,Language,Authors,Subjects,LoCC,Bookshelves\n"
        "15,Text,1991-06-01,\"Moby-Dick; or, The Whale\",en,\"Melville, Herman, 1819-1891\",Whaling,PS,Best Books\n")
    (cat / "header_meta.csv").write_text("id,title,authors,language\n20,Header Title,Someone,en\n")
    (tmp_path / "books.csv").write_text("id,title,authors,subjects,bookshelves,language,n_words\n"
                                        "15,Book 15,,,,en,123456\n20,Book 20,,,,en,99\n")
    for name, sub in (("BOOKS_DIR", "books"), ("CATALOG_DIR", "cat"), ("BOOKS_CSV", "books.csv")):
        monkeypatch.setattr(download, name, tmp_path / sub)
    monkeypatch.setattr(download, "http_get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("réseau")))
    download.main(["--metadata-only"])
    rows = (tmp_path / "books.csv").read_text().splitlines()
    assert rows[1] == "15,\"Moby-Dick; or, The Whale\",Herman Melville,Whaling,Best Books,en,123456"
    assert rows[2] == "20,Header Title,Someone,,,en,99"
