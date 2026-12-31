"""Read uploaded documents in a short-lived process. No Django or network services."""
import csv
import io
import json
import re
import struct
import sys
from contextlib import redirect_stdout
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

MAX_FILE = 8 * 1024 * 1024
SUFFIXES = ("docx", "doc", "xlsx", "xls", "xlsm", "csv", "tsv", "txt", "md",
            "html", "htm", "pdf", "pptx", "odt", "ods")


class Unreadable(ValueError):
    pass


def decode(blob):
    for encoding in ("utf-8-sig", "utf-16", "gb18030"):
        if encoding == "utf-16" and not blob.startswith((b"\xff\xfe", b"\xfe\xff")):
            continue
        try:
            text = blob.decode(encoding)
        except UnicodeError:
            continue
        if "\0" not in text:
            return text
    raise Unreadable("无法读取文本。请使用 UTF-8 或 GB18030 编码。")


def table_text(text, ext):
    if ext in ("csv", "tsv"):
        delimiter = "\t" if ext == "tsv" else ","
        try:
            delimiter = csv.Sniffer().sniff(text[:4096], delimiters=",;\t，").delimiter
        except csv.Error:
            pass
        yield list(csv.reader(io.StringIO(text), delimiter=delimiter))
        return
    table = []
    for line in text.splitlines():
        if "\t" in line or (line.count("|") >= 2 and not line.lstrip().startswith("#")):
            if not re.fullmatch(r"[ |:\-]+", line):
                table.append(line.split("\t") if "\t" in line else line.strip().strip("|").split("|"))
        else:
            if table:
                yield table
                table = []
            if line.strip():
                yield line
    if table:
        yield table


class VisibleHTML(HTMLParser):
    """Extract visible text and cells, never render the supplied markup."""
    breaks = {"br", "div", "p", "li", "article", "section", "h1", "h2", "h3", "body"}
    hidden = {"script", "head", "style", "template", "noscript", "svg"}

    def __init__(self):
        super().__init__()
        self.blocks, self.buf, self.row, self.table = [], [], [], []
        self.depth = 0
        self.snapshot = False
        self.in_cell = False

    def flush(self):
        text = "".join(self.buf).strip()
        if text:
            self.blocks.append(text)
        self.buf.clear()

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("id") == "snapshot":
            self.snapshot = True
        if tag in self.hidden:
            self.depth += 1
        if self.depth:
            return
        if tag in self.breaks or tag == "table":
            if self.in_cell:
                self.buf.append(" ")
            else:
                self.flush()
        elif tag in ("tr", "td", "th"):
            self.in_cell = tag != "tr"
            self.buf.clear()

    def handle_endtag(self, tag):
        if tag in self.hidden:
            self.depth = max(0, self.depth - 1)
        elif not self.depth:
            if tag in ("td", "th"):
                self.in_cell = False
                self.row.append("".join(self.buf).strip())
                self.buf.clear()
            elif tag == "tr":
                self.table.append(self.row)
                self.row = []
            elif tag == "table":
                self.blocks.append(self.table)
                self.table = []
            elif tag in self.breaks and not self.in_cell:
                self.flush()

    def handle_data(self, data):
        if not self.depth:
            self.buf.append(data)


def checked_zip(blob):
    package = ZipFile(io.BytesIO(blob))
    entries = package.infolist()
    if len(entries) > 2500 or sum(x.file_size for x in entries) > 64 * 1024**2:
        raise Unreadable("文件解压后过大。请删除无关图片或拆成几个文件。")
    for entry in entries:
        if entry.flag_bits & 1 or entry.file_size > 24 * 1024**2:
            raise Unreadable("文件已加密或单个工作表过大，请解密或拆分后再试。")
        if entry.filename.lower().endswith((".xml", ".rels")):
            raw = package.read(entry).replace(b"\0", b"")
            if b"<!ENTITY" in raw or b"<!DOCTYPE" in raw:
                raise Unreadable("文档包含不支持的 XML 声明。请另存为普通办公文档。")
    return package


def tag(node):
    return node.tag.rsplit("}", 1)[-1]


def office_text(node):
    return "".join((part.text or "") if tag(part) == "t" else
                   "\n" if tag(part) == "br" else "\t" if tag(part) == "tab" else ""
                   for part in node.iter()).strip()


def document_blocks(package, ext):
    if ext == "docx":
        names = ["word/document.xml"]
    else:
        names = sorted((n for n in package.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                       key=lambda n: int(re.search(r"(\d+)\.xml", n)[1]))
    def visit(node):
        kind = tag(node)
        if kind == "p":
            text = office_text(node)
            # Keep headings as candidates too: a heading may itself be a dated task.
            if text:
                yield text
        elif kind == "tbl":
            table = []
            merged = {}
            for row in node:
                if tag(row) != "tr":
                    continue
                values = []
                for cell in row:
                    if tag(cell) != "tc":
                        continue
                    col = len(values)
                    value = "\n".join(office_text(p) for p in cell if tag(p) == "p") or office_text(cell)
                    merge = next((e for e in cell.iter() if tag(e) == "vMerge"), None)
                    if merge is None:
                        merged.pop(col, None)
                    elif "restart" in merge.attrib.values():
                        merged[col] = value
                    elif not value:
                        value = merged.get(col, "")
                    values.append(value)
                table.append(values)
            yield table
        elif kind not in ("del", "moveFrom"):
            for child in node:
                yield from visit(child)
    for name in names:
        yield from visit(ET.fromstring(package.read(name)))


def odf_blocks(package):
    def visit(node):
        if tag(node) == "table":
            table = []
            for row in node.iter():
                if tag(row) != "table-row":
                    continue
                values = []
                for cell in row:
                    if tag(cell) not in ("table-cell", "covered-table-cell"):
                        continue
                    attrs = {k.rsplit("}", 1)[-1]: v for k, v in cell.attrib.items()}
                    repeat = min(128, int(attrs.get("number-columns-repeated", 1)))
                    values.extend([attrs.get("date-value") or "".join(cell.itertext())] * repeat)
                table.append(values)
            yield table
        elif tag(node) == "p":
            yield "".join(node.itertext())
        else:
            for child in node:
                yield from visit(child)
    yield from visit(ET.fromstring(package.read("content.xml")))


def cell_value(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def workbook(blob, ext):
    if ext == "xls":
        import xlrd
        book = xlrd.open_workbook(file_contents=blob, on_demand=True, logfile=io.StringIO())
        for sheet in book.sheets():
            if sheet.visibility:
                continue
            table = []
            for i in range(sheet.nrows):
                table.append([cell_value(xlrd.xldate_as_datetime(cell.value, book.datemode)
                              if cell.ctype == xlrd.XL_CELL_DATE else cell.value) for cell in sheet.row(i)])
            yield table
        book.release_resources()
    else:
        import openpyxl
        book = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True, keep_links=False)
        for sheet in book.worksheets:
            if sheet.sheet_state != "visible":
                continue
            sheet.reset_dimensions()
            table = []
            for row in sheet.iter_rows(values_only=True):
                if len(row) > 512 or len(table) >= 10000:
                    raise Unreadable("工作表范围太大，请仅保留任务区域。")
                if any(x is not None for x in row):
                    table.append([cell_value(x) for x in row])
            yield table
        book.close()


def binary_doc(blob):
    """Read the main story of unencrypted Word 97–2003 files via their piece table."""
    from xlrd.compdoc import CompDoc
    doc = CompDoc(blob, logfile=io.StringIO())
    word = doc.get_named_stream("WordDocument")
    flags = struct.unpack_from("<H", word, 10)[0]
    if flags & 0x0100 or word[:2] != b"\xec\xa5":
        raise Unreadable("无法读取此 Word 文件，请解密并另存为 DOCX。")
    table = doc.get_named_stream("1Table" if flags & 0x0200 else "0Table")
    start, length = struct.unpack_from("<II", word, 418)
    end = struct.unpack_from("<I", word, 76)[0]
    pieces = table[start:start + length]
    offset = 0
    while pieces[offset] == 1:
        offset += 3 + struct.unpack_from("<H", pieces, offset + 1)[0]
    if pieces[offset] != 2:
        raise Unreadable("不支持此 DOC 版本，请另存为 DOCX。")
    size = struct.unpack_from("<I", pieces, offset + 1)[0]
    offset += 5
    count = (size - 4) // 12
    if not 0 < count <= 50000 or size + offset > len(pieces):
        raise Unreadable("DOC 文本索引异常，请另存为 DOCX。")
    chunks = []
    for i in range(count):
        a, b = struct.unpack_from("<II", pieces, offset + 4*i)
        if a >= end:
            break
        pos = struct.unpack_from("<I", pieces, offset + 4*(count+1) + 8*i + 2)[0]
        compressed = pos & 0x40000000
        stride = 1 if compressed else 2
        pos = (pos & 0x3fffffff) // (2 if compressed else 1)
        data = word[pos:pos + stride * (min(b, end)-a)]
        chunks.append(data.decode("cp1252" if compressed else "utf-16le", "replace"))
    text = "".join(chunks).replace("\x0b", "\r")
    # In binary Word, cells and the additional end-of-row marker both use 0x07.
    for line in text.split("\r"):
        table = []
        while "\x07\x07" in line:
            if not table:
                row, line = line.split("\x07\x07", 1)
                table.append(row.split("\x07"))
            else:
                values = line.split("\x07", len(table[0]) + 1)
                if len(values) != len(table[0]) + 2 or values[-2]:
                    break
                table.append(values[:-2])
                line = values[-1]
        if table:
            yield table
        if line.strip():
            yield line.replace("\x07", " ")


def read(blob, ext, year):
    from task_rows import normalize
    if ext not in SUFFIXES or len(blob) > MAX_FILE:
        raise Unreadable("请上传支持的文件，大小不超过 8 MB。")
    if ext in ("doc", "xls") and not blob.startswith(b"\xd0\xcf\x11\xe0"):
        text = decode(blob)
        if re.search(r"<(?:html|table)\b", text, re.I):
            ext = "html"
        else:
            raise Unreadable("无法识别此旧版文件，请在 Office 中另存为 DOCX 或 XLSX。")
    if ext in ("docx", "xlsx", "xlsm", "pptx", "odt", "ods"):
        with checked_zip(blob) as package:
            if ext in ("xlsx", "xlsm"):
                return normalize(workbook(blob, ext), year)
            if ext in ("odt", "ods"):
                return normalize(odf_blocks(package), year)
            return normalize(document_blocks(package, ext), year)
    if ext == "doc":
        return normalize(binary_doc(blob), year)
    if ext == "xls":
        return normalize(workbook(blob, ext), year)
    if ext == "pdf":
        from pypdf import PdfReader
        pdf = PdfReader(io.BytesIO(blob))
        if pdf.is_encrypted or len(pdf.pages) > 80:
            raise Unreadable("请上传未加密、80 页以内的文字版 PDF。")
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        if not text.strip():
            raise Unreadable("PDF 中没有可提取的文字。扫描件请先做文字识别，或上传原始文档。")
        return normalize(table_text(text, "txt"), year)
    text = decode(blob)
    if ext in ("html", "htm"):
        parser = VisibleHTML()
        parser.feed(text)
        parser.close()
        parser.flush()
        if parser.snapshot:
            from mindmap import parse_map
            return parse_map(text.encode(), year)
        return normalize(parser.blocks, year)
    return normalize(table_text(text, ext), year)


if __name__ == "__main__":
    # The web process also enforces a wall-clock timeout. No uploaded file is executed.
    if sys.platform.startswith("linux"):
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (8, 9))
        resource.setrlimit(resource.RLIMIT_AS, (448 * 1024**2, 448 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    root = Path(__file__).resolve().parent
    sys.path[:0] = [str(root), str(root / "_task_readers.zip")]
    from task_rows import RowError
    try:
        with redirect_stdout(io.StringIO()):
            rows = read(sys.stdin.buffer.read(MAX_FILE + 1), sys.argv[1], int(sys.argv[2]))
        result = json.dumps({"rows": rows}, ensure_ascii=False, default=str).encode()
        if len(result) > 720000:
            raise Unreadable("识别内容过多，请拆分后再试。")
    except (Unreadable, RowError) as error:
        result = json.dumps({"error": str(error)}).encode()
    except Exception:
        result = json.dumps({"error": "未能读取文件，请检查格式、加密状态和文件内容，或另存为 DOCX、XLSX 或 CSV。"}).encode()
    sys.stdout.buffer.write(result)
