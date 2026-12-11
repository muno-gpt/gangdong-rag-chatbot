"""
수정된 .docx → docs/ PDF 3종 변환 스크립트 (서울디지털동행플라자 강동센터)

센터 문서를 .docx로 고친 뒤 docs/ 폴더의 PDF를 다시 만들 때 사용합니다.

  python tools/generate_docs_from_docx.py
  python tools/generate_docs_from_docx.py --source ~/Downloads/수정본폴더

- 기본 입력: tools/source_docx/*.docx  (파일 이름이 곧 결과 PDF 이름이 됩니다)
- 결과:      docs/<같은 이름>.pdf
- 변환 후 pypdf로 글자를 다시 뽑아, .docx의 모든 문단·표 칸 글자가 PDF에
  그대로 들어갔는지 스스로 확인하고 빠진 항목을 알려 줍니다.

한글 폰트는 아래 순서로 찾습니다.
  1) 환경변수 KOREAN_FONT_REGULAR / KOREAN_FONT_BOLD
  2) macOS: NanumGothic / AppleSDGothicNeo, Linux: 나눔·Noto 계열 TTF
  3) 폰트가 없으면 안내하고 종료합니다.
"""

from __future__ import annotations

import argparse
import html
import os
import re
import sys
import unicodedata
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    PageTemplate,
    Paragraph as RLParagraph,
    Spacer,
    Table as RLTable,
    TableStyle,
)

BASE_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = BASE_DIR / "docs"
DEFAULT_SOURCE = Path(__file__).resolve().parent / "source_docx"

ORG_NAME = "서울디지털동행플라자 강동센터"

ACCENT = colors.HexColor("#1d4ed8")
ACCENT_LIGHT = colors.HexColor("#e8efff")
ACCENT_BORDER = colors.HexColor("#c7d7fb")
INK = colors.HexColor("#111827")
BODY_INK = colors.HexColor("#1f2937")
MUTED = colors.HexColor("#5b6472")
LINE = colors.HexColor("#dfe4ec")
SOFT = colors.HexColor("#f6f8fc")

FONT = "Korean"
FONT_BOLD = "Korean-Bold"
SYMBOL_FONT = "Korean-Symbol"   # ①②③ 처럼 본문 폰트에 없는 글자만 따로 그립니다.

# 본문 폰트(NanumGothic)에 없는 원문자. 글자는 그대로 두고 다른 폰트로 그립니다.
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
CIRCLED_FALLBACK = {c: f"({i})" for i, c in enumerate(CIRCLED, start=1)}

FONT_CANDIDATES = [
    (str(Path.home() / "Library/Fonts/NanumGothic.ttf"),
     str(Path.home() / "Library/Fonts/NanumGothicBold.ttf")),
    ("/Library/Fonts/NanumGothic.ttf", "/Library/Fonts/NanumGothicBold.ttf"),
    ("/workspace/.fonts_tmp/NanumGothic-Regular.ttf", "/workspace/.fonts_tmp/NanumGothic-Bold.ttf"),
    ("/usr/share/fonts/truetype/nanum/NanumGothic.ttf", "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"),
    ("/usr/share/fonts/truetype/nanum/NanumBarunGothic.ttf", "/usr/share/fonts/truetype/nanum/NanumBarunGothicBold.ttf"),
    ("/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSansKR-Bold.ttf"),
]

SYMBOL_CANDIDATES = [
    "/workspace/.fonts_tmp/NotoSansKR-Medium-static.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf",
]


# ---------------------------------------------------------------------------
# 한글 폰트 등록
# ---------------------------------------------------------------------------

def register_font() -> None:
    """한글 TrueType 폰트를 reportlab에 등록합니다. (.otf/CFF는 지원되지 않습니다.)"""
    regular = os.environ.get("KOREAN_FONT_REGULAR")
    bold = os.environ.get("KOREAN_FONT_BOLD")

    candidates = []
    if regular:
        candidates.append((regular, bold or regular))
    candidates.extend(FONT_CANDIDATES)

    for reg_path, bold_path in candidates:
        if Path(reg_path).exists():
            pdfmetrics.registerFont(TTFont(FONT, reg_path))
            if Path(bold_path).exists():
                pdfmetrics.registerFont(TTFont(FONT_BOLD, bold_path))
            else:
                pdfmetrics.registerFont(TTFont(FONT_BOLD, reg_path))
            print(f"[font] {reg_path}")
            break
    else:
        print(
            "한글 TTF 폰트를 찾지 못했습니다.\n"
            "  - NanumGothic-Regular.ttf / NanumGothic-Bold.ttf 를 준비한 뒤\n"
            "  - KOREAN_FONT_REGULAR=/path/NanumGothic.ttf KOREAN_FONT_BOLD=/path/NanumGothicBold.ttf \\\n"
            "    python tools/generate_docs_from_docx.py\n"
            "  로 실행하세요."
        )
        sys.exit(1)

    # 원문자(①②③) 전용 폰트: 없으면 (1)(2)(3) 으로 대신 적습니다.
    for path in SYMBOL_CANDIDATES:
        if Path(path).exists():
            try:
                pdfmetrics.registerFont(TTFont(SYMBOL_FONT, path))
                print(f"[font] {path} (원문자)")
                return
            except Exception:
                continue
    globals()["SYMBOL_FONT"] = ""


# ---------------------------------------------------------------------------
# 스타일
# ---------------------------------------------------------------------------

def build_styles():
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        "D_Org", fontName=FONT_BOLD, fontSize=9, leading=13, textColor=ACCENT,
        wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_DocTitle", fontName=FONT_BOLD, fontSize=21, leading=29, textColor=INK,
        spaceBefore=2, spaceAfter=6, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_DocSub", fontName=FONT, fontSize=10.5, leading=16, textColor=MUTED,
        wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_H1", fontName=FONT_BOLD, fontSize=13.5, leading=19, textColor=INK,
        spaceBefore=15, spaceAfter=6, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_H2", fontName=FONT_BOLD, fontSize=11, leading=16, textColor=ACCENT,
        spaceBefore=9, spaceAfter=3, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_Body", fontName=FONT, fontSize=9.8, leading=16.2, textColor=BODY_INK,
        spaceAfter=5, alignment=TA_LEFT, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_Bullet", fontName=FONT, fontSize=9.8, leading=16.2, textColor=BODY_INK,
        leftIndent=11, firstLineIndent=-9, spaceAfter=2.5, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_Cell", fontName=FONT, fontSize=8.8, leading=13, textColor=INK, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_CellHead", fontName=FONT_BOLD, fontSize=8.8, leading=13, textColor=colors.white,
        wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_Note", fontName=FONT, fontSize=9, leading=14.8, textColor=colors.HexColor("#1e3a8a"),
        wordWrap="CJK",
    ))
    return styles


# ---------------------------------------------------------------------------
# .docx 읽기
# ---------------------------------------------------------------------------

def iter_blocks(document: Document):
    """본문에 나온 순서대로 문단과 표를 돌려줍니다."""
    body = document.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield Table(child, document)


def is_bullet(paragraph: Paragraph) -> bool:
    ppr = paragraph._p.pPr
    return ppr is not None and ppr.numPr is not None


def story_path_for(docx_path: Path) -> Path:
    """'01_센터_이용안내_공개-4a67….docx' → '@/docs/01_센터_이용안내_공개.pdf'

    macOS가 자모 분리(NFD)로 저장한 이름도 결과 PDF는 NFC로 만듭니다.
    """
    stem = unicodedata.normalize("NFC", re.sub(r"-[0-9a-f]{32}$", "", docx_path.stem))
    return DOCS_DIR / f"{stem}.pdf"


def read_meta(blocks) -> tuple[dict, list]:
    """머리말(기관명·제목·부제)과 문서 정보 표를 뽑습니다."""
    meta = {"org": ORG_NAME, "title": "", "subtitle": ""}
    rest = []
    meta_taken = False
    for block in blocks:
        if isinstance(block, Paragraph):
            style = block.style.name
            text = block.text.strip()
            if not text:
                continue
            if style == "GD 조직명":
                meta["org"] = text
                continue
            if style == "GD 문서 제목":
                meta["title"] = text
                continue
            if style == "GD 부제":
                meta["subtitle"] = text
                continue
            rest.append(block)
            continue

        if not meta_taken and len(block.rows) == 3 and len(block.columns) == 4:
            rows = [[c.text.strip() for c in row.cells] for row in block.rows]
            info = {}
            for label, value, label2, value2 in rows:
                info[label] = value
                info[label2] = value2
            meta.update({
                "doc_no": info.get("문서번호", ""),
                "access_label": info.get("접근권한", ""),
                "issued": info.get("발행일", ""),
                "owner": info.get("담당", ""),
                "kind": info.get("문서 성격", ""),
                "audience": info.get("적용 대상", ""),
            })
            meta_taken = True
            continue
        rest.append(block)
    if not meta["title"]:
        meta["title"] = docx_path_safe_title(docx_path_holder[0])
    return meta, rest


docx_path_holder: list[Path] = []


def docx_path_safe_title(path: Path) -> str:
    stem = unicodedata.normalize("NFC", re.sub(r"-[0-9a-f]{32}$", "", path.stem))
    return re.sub(r"^\d+[_\-\s]*", "", stem).replace("_", " ").strip()


# ---------------------------------------------------------------------------
# 글자 → reportlab 문단
# ---------------------------------------------------------------------------

def esc(text: str) -> str:
    """reportlab 문단 문법에서 특수문자를 안전하게 바꾸고, 원문자는 전용 폰트로 그립니다."""
    text = html.escape(text, quote=False)
    if SYMBOL_FONT:
        for char in CIRCLED:
            if char in text:
                text = text.replace(char, f'<font name="{SYMBOL_FONT}">{char}</font>')
    else:
        for char, alt in CIRCLED_FALLBACK.items():
            text = text.replace(char, alt)
    return text.replace("\n", "<br/>")


# ---------------------------------------------------------------------------
# 문서 조립
# ---------------------------------------------------------------------------

class DocBuilder:
    def __init__(self, path: Path, meta: dict, styles):
        self.path = path
        self.meta = meta
        self.styles = styles
        self.story: list = []

        doc = BaseDocTemplate(
            str(path),
            pagesize=A4,
            leftMargin=19 * mm,
            rightMargin=19 * mm,
            topMargin=20 * mm,
            bottomMargin=17 * mm,
            title=meta["title"],
            author=meta["org"],
            subject=f'{meta.get("doc_no", "")} · 접근권한 {meta.get("access_label", "")}',
        )
        frame = Frame(
            doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body",
            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
        )
        doc.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=self._decorate)])
        self.doc = doc

    def _decorate(self, canvas, doc):
        canvas.saveState()
        width, height = A4
        canvas.setFillColor(ACCENT)
        canvas.rect(0, height - 6, width, 6, stroke=0, fill=1)

        canvas.setFont(FONT, 7.6)
        canvas.setFillColor(MUTED)
        if doc.page > 1:
            canvas.drawString(19 * mm, height - 14 * mm, f'{self.meta["title"]} · {self.meta["org"]}')
        canvas.drawRightString(width - 19 * mm, height - 14 * mm, self.meta.get("doc_no", ""))

        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.6)
        canvas.line(19 * mm, 12.5 * mm, width - 19 * mm, 12.5 * mm)
        canvas.setFont(FONT, 7.4)
        canvas.setFillColor(MUTED)
        canvas.drawString(
            19 * mm, 8 * mm,
            f'{self.meta.get("doc_no", "")} · {self.meta.get("access_label", "")} · {self.meta.get("issued", "")}',
        )
        canvas.drawRightString(width - 19 * mm, 8 * mm, f'{doc.page} / {self.meta["title"]}')
        canvas.restoreState()

    def title_block(self):
        s = self.styles
        self.story.append(RLParagraph(esc(self.meta["org"]), s["D_Org"]))
        self.story.append(RLParagraph(esc(self.meta["title"]), s["D_DocTitle"]))
        if self.meta.get("subtitle"):
            self.story.append(RLParagraph(esc(self.meta["subtitle"]), s["D_DocSub"]))
        self.story.append(Spacer(1, 8))

        rows = [
            ["문서번호", self.meta.get("doc_no", ""), "접근권한", self.meta.get("access_label", "")],
            ["발행일", self.meta.get("issued", ""), "담당", self.meta.get("owner", "")],
            ["문서 성격", self.meta.get("kind", ""), "적용 대상", self.meta.get("audience", "")],
        ]
        table = RLTable(rows, colWidths=[24 * mm, 58 * mm, 24 * mm, 60 * mm])
        table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), FONT),
            ("FONTSIZE", (0, 0), (-1, -1), 8.2),
            ("TEXTCOLOR", (0, 0), (0, -1), MUTED),
            ("TEXTCOLOR", (2, 0), (2, -1), MUTED),
            ("FONTNAME", (1, 0), (1, -1), FONT_BOLD),
            ("FONTNAME", (3, 0), (3, -1), FONT_BOLD),
            ("BACKGROUND", (0, 0), (-1, -1), SOFT),
            ("BOX", (0, 0), (-1, -1), 0.6, LINE),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.white),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 4.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ]))
        self.story.append(table)
        self.story.append(Spacer(1, 4))

    # -- 문단 -----------------------------------------------------------
    def h1(self, text):
        self.story.append(RLParagraph(esc(text), self.styles["D_H1"]))

    def h2(self, text):
        self.story.append(RLParagraph(esc(text), self.styles["D_H2"]))

    def body(self, text):
        text = text.strip()
        if not text:
            return
        # 한 문단 안에 '- '로 시작하는 줄이 섞여 있으면(사용자가 docx에서 줄만 바꾼 경우)
        # 첫 줄은 본문, 나머지는 글머리로 나눠 그립니다. 글자는 그대로 둡니다.
        lines = [line.strip() for line in text.split("\n")]
        head = lines[0]
        if head:
            self.story.append(RLParagraph(esc(head), self.styles["D_Body"]))
        for line in lines[1:]:
            if not line:
                continue
            if line.startswith(("-", "·", "•")):
                marker, rest = line[0], line[1:].strip()
                self.story.append(RLParagraph(f"· {esc(rest)}", self.styles["D_Bullet"]))
            else:
                self.story.append(RLParagraph(esc(line), self.styles["D_Body"]))

    def bullet(self, text):
        self.story.append(RLParagraph(f"· {esc(text.strip())}", self.styles["D_Bullet"]))

    # -- 표 -------------------------------------------------------------
    def note(self, text: str):
        label, body = "안내", text
        if " · " in text:
            head, tail = text.split(" · ", 1)
            if 0 < len(head) <= 14 and "\n" not in head:
                label, body = head, tail
        content = RLParagraph(f"<b>{esc(label)}</b> · {esc(body)}", self.styles["D_Note"])
        table = RLTable([[content]], colWidths=[166 * mm])
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), ACCENT_LIGHT),
            ("BOX", (0, 0), (-1, -1), 0.6, ACCENT_BORDER),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))
        self.story.append(Spacer(1, 3))
        self.story.append(table)
        self.story.append(Spacer(1, 6))

    def data_table(self, rows: list[list[str]]):
        widths = column_widths(rows)
        data = [
            [RLParagraph(esc(cell), self.styles["D_CellHead"]) for cell in rows[0]]
        ] + [
            [RLParagraph(esc(cell) if cell else "", self.styles["D_Cell"]) for cell in row]
            for row in rows[1:]
        ]
        table = RLTable(data, colWidths=widths, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), ACCENT),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT]),
            ("GRID", (0, 0), (-1, -1), 0.4, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ]))
        self.story.append(Spacer(1, 3))
        self.story.append(table)
        self.story.append(Spacer(1, 6))

    def build(self):
        # 제목만 페이지 끝에 남지 않도록, 제목과 바로 다음 문단을 함께 묶습니다.
        merged: list = []
        index = 0
        while index < len(self.story):
            item = self.story[index]
            is_heading = isinstance(item, RLParagraph) and getattr(item.style, "name", "") in ("D_H1", "D_H2")
            nxt = self.story[index + 1] if index + 1 < len(self.story) else None
            if is_heading and isinstance(nxt, RLParagraph) and getattr(nxt.style, "name", "") in ("D_Body", "D_Bullet"):
                merged.append(KeepTogether([item, nxt]))
                index += 2
                continue
            merged.append(item)
            index += 1

        self.doc.build(merged)
        print(f"[doc] {self.path.name} ({self.path.stat().st_size / 1024:.1f} KB)")


def _text_mm(text: str, font_size: float = 8.8) -> float:
    """한 칸의 글자가 한 줄에 들어가는 데 필요한 폭(대략, 여백 포함)."""
    width_pt = 0.0
    for char in text:
        wide = unicodedata.east_asian_width(char) in ("W", "F", "A")
        width_pt += font_size * (1.0 if wide else 0.55)
    return width_pt * 0.3528 + 3.8     # + 좌우 여백


def column_widths(rows: list[list[str]], total_mm: float = 166) -> list[float]:
    """칸 내용이 한 줄에 들어가는 폭을 기준으로 열 폭을 나눕니다.

    좁은 열(‘상황’ 등)에서 ‘안내 챗봇 오류’처럼 짧은 말이 두 줄로 끊기지 않도록,
    각 열의 가장 긴 칸이 들어갈 만큼은 먼저 확보하고 남는 폭을 비율대로 나눕니다.
    """
    total = total_mm * mm
    columns = len(rows[0])
    desired = []
    for col in range(columns):
        need = max((_text_mm(row[col]) for row in rows), default=20)
        desired.append(min(max(need, 22.0), 82.0) * mm)

    scale = total / sum(desired)
    return [width * scale for width in desired]


# ---------------------------------------------------------------------------
# 확인: .docx 글자가 PDF에 그대로 들어갔는지
# ---------------------------------------------------------------------------

def normalize(text: str) -> str:
    return re.sub(r"\s+", "", text)


def docx_pieces(path: Path) -> list[str]:
    """문단·표 칸 단위 글자(공백 제거) 목록."""
    document = Document(path)
    pieces = []

    def add(text: str) -> None:
        text = re.sub(r"^[\s·•\-–]+", "", text).strip()   # 글머리 기호는 모양만 다르므로 뺍니다.
        if len(normalize(text)) >= 2:
            pieces.append(text)

    for block in iter_blocks(document):
        if isinstance(block, Paragraph):
            # 문단 안에서 줄만 바꾼 경우(글머리)는 줄 단위로 확인합니다.
            for line in block.text.split("\n"):
                add(line)
        else:
            for row in block.rows:
                for cell in row.cells:
                    add(cell.text)
    return pieces


def verify(pdf_path: Path, docx_path: Path) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    pdf_text = normalize("\n".join((page.extract_text() or "") for page in reader.pages))
    missing = []
    for piece in docx_pieces(docx_path):
        if normalize(piece) not in pdf_text:
            missing.append(piece)
    return missing


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------

def build_one(docx_path: Path, styles) -> tuple[Path, dict]:
    global docx_path_holder
    docx_path_holder = [docx_path]
    document = Document(docx_path)
    meta, blocks = read_meta(list(iter_blocks(document)))

    path = story_path_for(docx_path)
    builder = DocBuilder(path, meta, styles)
    builder.title_block()

    for block in blocks:
        if isinstance(block, Paragraph):
            style = block.style.name
            text = block.text
            if not text.strip():
                continue
            if style == "Heading 1":
                builder.h1(text)
            elif style == "Heading 2":
                builder.h2(text)
            elif is_bullet(block):
                builder.bullet(text)
            else:
                builder.body(text)
            continue

        rows = [[c.text for c in row.cells] for row in block.rows]
        if len(rows) == 1 and len(rows[0]) == 1:
            builder.note(rows[0][0])
        else:
            builder.data_table(rows)

    builder.build()
    return path, meta


def main() -> int:
    parser = argparse.ArgumentParser(description="수정된 .docx로 docs/ PDF를 다시 만듭니다.")
    parser.add_argument("--source", default=str(DEFAULT_SOURCE), help=".docx 파일이 있는 폴더")
    parser.add_argument("--no-check", action="store_true", help="PDF 글자 대조를 건너뜁니다")
    args = parser.parse_args()

    register_font()
    styles = build_styles()

    source = Path(args.source).expanduser()
    files = sorted(source.glob("*.docx")) if source.is_dir() else [source]
    files = [f for f in files if not f.name.startswith("~$")]
    if not files:
        print(f"[error] .docx 파일이 없습니다: {source}")
        return 1

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    problems = 0
    for docx_path in files:
        path, meta = build_one(docx_path, styles)
        if args.no_check:
            continue
        missing = verify(path, docx_path)
        if missing:
            problems += len(missing)
            print(f"[check] {path.name}: PDF에서 찾지 못한 .docx 항목 {len(missing)}개")
            for item in missing:
                print(f"        - {item[:60]}")
        else:
            print(f"[check] {path.name}: .docx의 모든 문단·표 칸이 PDF에 들어갔습니다")

    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
