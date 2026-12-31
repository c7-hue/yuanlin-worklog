"""Read the editable map's JSON snapshot only. Never execute uploaded HTML."""
import hashlib
import json
import re
from datetime import date
from html.parser import HTMLParser


class Snapshot(HTMLParser):
    content = None
    reading = False

    def handle_starttag(self, tag, attrs):
        self.reading = tag == "script" and dict(attrs).get("id") == "snapshot"

    def handle_data(self, data):
        if self.reading:
            self.content = data

    def handle_endtag(self, tag):
        self.reading = False


def parse_map(blob, year):
    reader = Snapshot()
    reader.feed(blob.decode("utf-8-sig"))
    maps = json.loads(reader.content or "[]")
    rows = []

    def add(path, title, nodes, stamp=None):
        due = None
        if stamp:
            month, day = map(int, stamp.groups())
            due = date(year + (month == 1 and december_start), month, day)
        details = []
        for node in nodes:
            details.append(node[0])
            for label, text in node[1]:
                details.append("· " + label + "　" + text)
        details = "\n".join(details)
        if not title.strip() or len(title) > 100 or len(details) > 3000 or "\0" in title + details:
            raise ValueError
        identity = json.dumps([maps[0][0][:2], path, title], ensure_ascii=False)
        rows.append(dict(title=title, date=due, details=details,
                         source_key=hashlib.sha256(identity.encode()).hexdigest()))

    stamp_re = re.compile(r"(\d{1,2})\.(\d{1,2})$")
    december_start = bool(maps and re.search(r"12\.\d+$", maps[0][1][0][0]))
    for index, page in enumerate(maps):
        section = page[0][1]
        for side in page[1:]:
            for group, _, nodes in side:
                stamp = stamp_re.search(group)
                name = stamp_re.sub("", group).strip()
                if stamp:
                    add(section, name, nodes, stamp)
                elif index == 0 or any(stamp_re.search(n[0]) for n in nodes):
                    for node in nodes:
                        title = stamp_re.sub("", node[0]).strip()
                        add([section, name], title, [[name, node[1]]], stamp_re.search(node[0]))
                else:
                    add(section, section + " · " + name, nodes)
    if not rows or len(rows) > 300 or len({r["source_key"] for r in rows}) != len(rows):
        raise ValueError
    return rows
