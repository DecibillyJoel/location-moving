import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from tool.sources import cbsa

HEADER = [
    "CBSA Code", "Metropolitan Division Code", "CSA Code", "CBSA Title",
    "Metropolitan/Micropolitan Statistical Area", "Metropolitan Division Title",
    "CSA Title", "County/County Equivalent", "State Name", "FIPS State Code",
    "FIPS County Code", "Central/Outlying County",
]
ROWS = [
    ["38300", "", "", "Pittsburgh, PA", "Metropolitan Statistical Area", "", "", "Allegheny County", "Pennsylvania", "42", "003", "Central"],
    ["10500", "", "", "Albany, GA", "Metropolitan Statistical Area", "", "", "Dougherty County", "Georgia", "13", "095", "Central"],
]


def mini_xlsx(rows):
    shared = []

    def row_xml(index, values):
        cells = []
        for i, value in enumerate(values):
            if value == "":
                continue
            shared.append(value)
            cells.append(f'<c r="{chr(65 + i)}{index}" t="s"><v>{len(shared) - 1}</v></c>')
        return f'<row r="{index}">{"".join(cells)}</row>'

    body = row_xml(1, ["Table with row headers"]) + row_xml(2, ["List 1"]) + row_xml(3, HEADER) + "".join(
        row_xml(i + 4, row) for i, row in enumerate(rows)
    )
    sheet = (
        '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{body}</sheetData></worksheet>"
    )
    strings = "".join(f"<si><t>{text}</t></si>" for text in shared)
    shared_xml = (
        '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"{strings}</sst>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("xl/sharedStrings.xml", shared_xml)
        archive.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


class FakeResponse:
    def __init__(self, content):
        self.content = content
        self.status_code = 200

    def raise_for_status(self):
        return None


class CbsaTests(unittest.TestCase):
    def test_parse_delineation_reads_counties(self):
        got = cbsa.parse_delineation(mini_xlsx(ROWS))
        self.assertEqual(
            got,
            [
                {"county_fips": "42003", "cbsa_code": "38300", "cbsa_title": "Pittsburgh, PA", "cbsa_type": "Metropolitan Statistical Area"},
                {"county_fips": "13095", "cbsa_code": "10500", "cbsa_title": "Albany, GA", "cbsa_type": "Metropolitan Statistical Area"},
            ],
        )

    def test_ensure_delineation_downloads_once(self):
        with tempfile.TemporaryDirectory() as d:
            calls = []

            def http(url, timeout=None):
                calls.append(url)
                return FakeResponse(mini_xlsx(ROWS))

            path = cbsa.ensure_delineation(Path(d) / "list1_2023.xlsx", http=http)
            self.assertEqual(calls, [cbsa.URL])
            self.assertTrue(path.exists())
            cbsa.ensure_delineation(Path(d) / "list1_2023.xlsx", http=http)
            self.assertEqual(len(calls), 1)
            self.assertEqual(len(cbsa.fetch_counties(Path(d) / "list1_2023.xlsx", http=http)), 2)

    def test_ensure_delineation_does_not_cache_bad_download(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "list1_2023.xlsx"
            with self.assertRaises(RuntimeError):
                cbsa.ensure_delineation(
                    path, http=lambda url, timeout=None: FakeResponse(b"not a zip")
                )
            self.assertFalse(path.exists())


class CbsaErrorTests(unittest.TestCase):
    def test_fetch_counties_wraps_download_error(self):
        import requests

        class Response(FakeResponse):
            def raise_for_status(self):
                raise requests.HTTPError("503 Server Error")

        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError):
                cbsa.fetch_counties(Path(d) / "list1_2023.xlsx", http=lambda url, timeout=None: Response(b""))

    def test_fetch_counties_wraps_parse_error(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError):
                cbsa.fetch_counties(Path(d) / "list1_2023.xlsx", http=lambda url, timeout=None: FakeResponse(b"not a zip"))
