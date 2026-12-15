"""Small synthetic UTF-8 / Excel input adapters. Only the documented single-sheet grid."""

import base64
import binascii
import csv
import io
import re
import zipfile
from datetime import datetime
from xml.etree import ElementTree as XML

import xlsxwriter
from pydantic import ValidationError

from .catalog import AREAS, CHANNELS, EDITABLE, HEALTH, JOBS
from .identity import Failure
from .models import Lead

COLUMNS = list(Lead.model_fields)
LIMIT = 201
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def fixture(i):
    def pick(d):
        return list(d)[i % len(d)]

    return Lead(
        name_token=f"demo_n_{i:02}",
        phone_token=f"demo_p_{i:02}",
        birth_ym=pick(EDITABLE["birth_ym"]),
        area_text=pick(AREAS),
        job_type=pick(JOBS),
        has_ebike=(True, None, False)[i % 3],
        start_text=pick(EDITABLE["start_text"]),
        experience_text=pick(EDITABLE["experience_text"]),
        health_cert=pick(HEALTH),
        source_channel=pick(CHANNELS),
        station_id=list(EDITABLE["station_id"])[(i + 1) % 3],
        status="complete",
    )


def examples():
    # 100 rows = 90 distinct contact tokens + ten repeated contacts. No staff names or contact numbers.
    return [fixture(i % 90) for i in range(100)]


def render(kind):
    rows = [COLUMNS]
    for person in examples():
        cols = person.model_dump()
        cols["has_ebike"] = {True: "yes", False: "no", None: "unknown"}[cols["has_ebike"]]
        rows.append([cols[k] for k in COLUMNS])
    if kind == "csv":
        s = io.StringIO(newline="")
        csv.writer(s).writerows(rows)
        return s.getvalue().encode("utf-8-sig")
    out = io.BytesIO()
    with xlsxwriter.Workbook(
        out, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    ) as book:
        book.set_properties({"title": "模拟报名数据", "created": datetime(2026, 1, 1)})
        sheet = book.add_worksheet("模拟线索")
        sheet.freeze_panes(1, 1)
        sheet.set_column(0, len(COLUMNS) - 1, 21)
        fmt = book.add_format({"bold": True, "font_color": "white", "bg_color": "#114944"})
        for idx, items in enumerate(rows):
            sheet.write_row(idx, 0, items, fmt if idx == 0 else None)
    return out.getvalue()


def excel(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as file:
        info = file.infolist()
        paths = file.namelist()
        if (
            len(info) > 64
            or len(paths) != len(set(paths))
            or sum(x.file_size for x in info) > 3_000_000
            or any(p.endswith(".bin") or p.startswith("xl/externalLinks/") for p in paths)
            or [p for p in paths if re.fullmatch(r"xl/worksheets/sheet\d+.xml", p)]
            != ["xl/worksheets/sheet1.xml"]
        ):
            raise ValueError("one simple sheet only")

        def xml(path):
            content = file.read(path)
            if b"<!" in content or b"\x00" in content:
                raise ValueError("plain XML only")
            return XML.fromstring(content)

        def text(el):
            return "".join(t.text or "" for t in el.iter(NS + "t"))

        strings = []
        if "xl/sharedStrings.xml" in paths:
            strings = [text(x) for x in xml("xl/sharedStrings.xml").iter(NS + "si")]
        rows = []
        for row in xml("xl/worksheets/sheet1.xml").iter(NS + "row"):
            values = []
            for cell in row.findall(NS + "c"):
                expected = chr(65 + len(values)) + str(len(rows) + 1)
                if cell.get("r") != expected or cell.find(NS + "f") is not None:
                    raise ValueError("order of cells")
                if cell.get("t") == "s":
                    idx = int(cell.findtext(NS + "v"))
                    if idx < 0:
                        raise ValueError("index")
                    data = strings[idx]
                elif cell.get("t") == "inlineStr":
                    data = text(cell)
                else:
                    data = cell.findtext(NS + "v")
                values.append(data)
            rows.append(values)
            if len(rows) > LIMIT:
                raise ValueError("too long")
        return rows


def parse(data):
    try:
        raw = base64.b64decode(data.content_base64, validate=True)
        grid = (
            list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True))
            if data.format == "csv"
            else excel(raw)
        )
        if not 2 <= len(grid) <= LIMIT or grid[0] != COLUMNS:
            raise ValueError("grid")
        leads = []
        for values in grid[1:]:
            record = dict(zip(COLUMNS, values, strict=True))
            record["has_ebike"] = {"yes": True, "no": False, "unknown": None}[record["has_ebike"]]
            leads.append(Lead.model_validate(record))
        return leads
    except (
        ValidationError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        UnicodeError,
        zipfile.BadZipFile,
        XML.ParseError,
        binascii.Error,
        csv.Error,
        RuntimeError,
        OSError,
        EOFError,
    ) as exc:
        raise Failure(
            422, "bad_file", "请按示例表头与模拟选项填写，最多 200 行。未导入任何记录。"
        ) from exc
