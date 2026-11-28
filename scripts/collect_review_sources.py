"""인증키 없이 공개 DART 보고서의 사업·주석 위치와 원문 해시를 확인한다."""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]


class SectionText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = False

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())


def section_kind(title):
    if "매출 및 수주" in title:
        return "business"
    if not title.endswith("(연결)"):
        return None
    if "재고자산" in title:
        return "inventory"
    if "무형자산" in title or "영업권" in title:
        return "intangible"
    if "고객과의 계약" in title or "주요기술이전 계약" in title:
        return "revenue"
    return None


def collect(destination, scratch):
    scratch.mkdir(parents=True, exist_ok=True)
    result = {}
    for raw_path in sorted((ROOT / "outputs").glob("*_raw.csv")):
        raw = pd.read_csv(raw_path, dtype=str, keep_default_na=False,
                          encoding="utf-8-sig")
        receipts = set(raw["rcept_no"]) - {""}
        if len(receipts) != 1:
            raise ValueError(f"{raw_path.name}: 접수번호를 하나로 특정할 수 없습니다.")
        receipt = receipts.pop()
        response = requests.get("https://dart.fss.or.kr/dsaf001/main.do",
                                params={"rcpNo": receipt}, timeout=45)
        response.raise_for_status()
        response.encoding = "utf-8"
        sections = []
        for block in re.split(r"var node\d = \{\};", response.text)[1:]:
            fields = dict(re.findall(
                r"""\['(text|rcpNo|dcmNo|eleId|offset|length|dtd)'\]\s*=\s*"([^"]*)"
                """.strip(), block))
            kind = section_kind(fields.get("text", ""))
            if kind is None:
                continue
            params = {key: fields[key] for key in
                      ("rcpNo", "dcmNo", "eleId", "offset", "length", "dtd")}
            if params["rcpNo"] != receipt:
                raise ValueError("목차의 접수번호가 원본 CSV와 다릅니다.")
            page = requests.get("https://dart.fss.or.kr/report/viewer.do",
                                params=params, timeout=45)
            page.raise_for_status()
            page.encoding = "utf-8"
            text = SectionText()
            text.feed(page.text)
            normalized = "\n".join(text.parts)
            heading = re.sub(r"\s*\(연결\)$", "", fields["text"])
            if heading not in normalized:
                raise ValueError(f"{fields['text']}: 요청한 원문 구역을 확인하지 못했습니다.")
            sha = hashlib.sha256(page.content).hexdigest()
            filename = f"{receipt}_{fields['eleId']}.txt"
            (scratch / filename).write_text(normalized, encoding="utf-8")
            sections.append({
                "kind": kind, "title": fields["text"], "url": page.url,
                "receipt": receipt, "sha256": sha,
                "checkedAt": datetime.now(timezone.utc).isoformat(),
                "status": "원문 위치 확인",
            })
        result[receipt] = sections
        print(receipt, len(sections), "개 원문 구역 확인", flush=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    temporary.replace(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", type=Path,
                        default=ROOT / "data" / "review_sources.json")
    parser.add_argument("--scratch", type=Path, required=True)
    args = parser.parse_args()
    collect(args.destination, args.scratch)
