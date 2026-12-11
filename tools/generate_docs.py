"""
샘플 문서 PDF 생성 스크립트 (서울디지털동행플라자 강동센터)

docs/ 폴더에 들어가는 3종 PDF를 reportlab으로 다시 만들 때 사용합니다.
프로젝트 실행에는 필요 없고(생성된 PDF가 이미 포함되어 있음), 문서 내용을
수정하거나 새로 만들 때만 실행하세요.

  python tools/generate_docs.py

한글 폰트는 아래 순서로 자동 탐색합니다.
  1) 환경변수 KOREAN_FONT_REGULAR / KOREAN_FONT_BOLD
  2) macOS: NanumGothic / AppleSDGothicNeo, Linux: 나눔·Noto 계열 TTF
한글 폰트를 찾지 못하면 안내 문구를 출력하고 종료합니다.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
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
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

BASE_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = BASE_DIR / "docs"

ACCENT = colors.HexColor("#1d4ed8")
ACCENT_LIGHT = colors.HexColor("#e8efff")
INK = colors.HexColor("#111827")
MUTED = colors.HexColor("#5b6472")
LINE = colors.HexColor("#dfe4ec")
SOFT = colors.HexColor("#f6f8fc")

# ---------------------------------------------------------------------------
# 한글 폰트 등록
# ---------------------------------------------------------------------------

FONT_CANDIDATES = [
    ("/workspace/.fonts_tmp/NanumGothic-Regular.ttf", "/workspace/.fonts_tmp/NanumGothic-Bold.ttf"),
    ("/usr/share/fonts/truetype/nanum/NanumGothic.ttf", "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"),
    ("/usr/share/fonts/truetype/nanum/NanumBarunGothic.ttf", "/usr/share/fonts/truetype/nanum/NanumBarunGothicBold.ttf"),
    (str(Path.home() / "Library/Fonts/NanumGothic.ttf"), str(Path.home() / "Library/Fonts/NanumGothicBold.ttf")),
    ("/Library/Fonts/NanumGothic.ttf", "/Library/Fonts/NanumGothicBold.ttf"),
    ("/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSansKR-Bold.ttf"),
]

FONT = "Korean"
FONT_BOLD = "Korean-Bold"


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
            return

    print(
        "한글 TTF 폰트를 찾지 못했습니다.\n"
        "  - NanumGothic-Regular.ttf / NanumGothic-Bold.ttf 를 준비한 뒤\n"
        "  - KOREAN_FONT_REGULAR=/path/NanumGothic.ttf KOREAN_FONT_BOLD=/path/NanumGothicBold.ttf \\\n"
        "    python tools/generate_docs.py\n"
        "  로 실행하세요. (이미 생성된 PDF는 docs/ 에 들어 있으므로 실행에는 문제가 없습니다.)"
    )
    sys.exit(1)


# ---------------------------------------------------------------------------
# 스타일
# ---------------------------------------------------------------------------

def build_styles():
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        "D_DocTitle", fontName=FONT_BOLD, fontSize=21, leading=29, textColor=INK,
        spaceAfter=6, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_DocSub", fontName=FONT, fontSize=10.5, leading=16, textColor=MUTED, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_Org", fontName=FONT_BOLD, fontSize=9, leading=13, textColor=ACCENT, spaceAfter=10, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_H1", fontName=FONT_BOLD, fontSize=13.5, leading=19, textColor=INK,
        spaceBefore=16, spaceAfter=7, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_H2", fontName=FONT_BOLD, fontSize=11, leading=16, textColor=ACCENT,
        spaceBefore=10, spaceAfter=4, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_Body", fontName=FONT, fontSize=9.8, leading=16.2, textColor=colors.HexColor("#1f2937"),
        spaceAfter=5, alignment=TA_LEFT,
    ))
    styles.add(ParagraphStyle(
        "D_Bullet", fontName=FONT, fontSize=9.8, leading=16.2, textColor=colors.HexColor("#1f2937"),
        leftIndent=10, firstLineIndent=-8, spaceAfter=2.5,
    ))
    styles.add(ParagraphStyle(
        "D_Cell", fontName=FONT, fontSize=8.8, leading=13, textColor=INK,
    ))
    styles.add(ParagraphStyle(
        "D_CellHead", fontName=FONT_BOLD, fontSize=8.8, leading=13, textColor=colors.white, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        "D_Note", fontName=FONT, fontSize=9, leading=14.6, textColor=colors.HexColor("#1e3a8a"),
    ))
    styles.add(ParagraphStyle(
        "D_Footer", fontName=FONT, fontSize=7.6, leading=10, textColor=MUTED, wordWrap="CJK",
    ))
    return styles


# ---------------------------------------------------------------------------
# 문서 조립 도구
# ---------------------------------------------------------------------------

class DocBuilder:
    """reportlab으로 A4 문서를 조립하는 작은 도우미."""

    def __init__(self, path: Path, meta: dict, styles):
        self.path = path
        self.meta = meta
        self.styles = styles
        self.story = []

        doc = BaseDocTemplate(
            str(path),
            pagesize=A4,
            leftMargin=19 * mm,
            rightMargin=19 * mm,
            topMargin=20 * mm,
            bottomMargin=17 * mm,
            title=meta["title"],
            author="서울디지털동행플라자 강동센터",
            subject=f'{meta["doc_no"]} · 접근권한 {meta["access_label"]}',
        )
        frame = Frame(
            doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body",
            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
        )
        doc.addPageTemplates([
            PageTemplate(id="main", frames=[frame], onPage=self._decorate),
        ])
        self.doc = doc

    def _decorate(self, canvas, doc):
        canvas.saveState()
        width, height = A4
        # 상단 얇은 액센트 바
        canvas.setFillColor(ACCENT)
        canvas.rect(0, height - 6, width, 6, stroke=0, fill=1)
        # 머리글 (1쪽은 표지 성격이라 문서번호만 표시)
        canvas.setFont(FONT, 7.6)
        canvas.setFillColor(MUTED)
        if doc.page > 1:
            canvas.drawString(19 * mm, height - 14 * mm, f'{self.meta["title"]} · {self.meta["org"]}')
        canvas.drawRightString(width - 19 * mm, height - 14 * mm, self.meta["doc_no"])
        # 꼬리글
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.6)
        canvas.line(19 * mm, 12.5 * mm, width - 19 * mm, 12.5 * mm)
        canvas.setFont(FONT, 7.4)
        canvas.setFillColor(MUTED)
        canvas.drawString(
            19 * mm, 8 * mm,
            f'{self.meta["doc_no"]} · {self.meta["access_label"]} · {self.meta["issued"]}',
        )
        canvas.drawRightString(width - 19 * mm, 8 * mm, f"{doc.page} / {self.meta['title']}")
        canvas.restoreState()

    # -- 구성 요소 -------------------------------------------------------
    def title_block(self):
        s = self.styles
        self.story.append(Paragraph(self.meta["org"], s["D_Org"]))
        self.story.append(Paragraph(self.meta["title"], s["D_DocTitle"]))
        self.story.append(Paragraph(self.meta["subtitle"], s["D_DocSub"]))
        self.story.append(Spacer(1, 8))

        rows = [
            ["문서번호", self.meta["doc_no"], "접근권한", self.meta["access_label"]],
            ["발행일", self.meta["issued"], "담당", self.meta["owner"]],
            ["문서 성격", self.meta["kind"], "적용 대상", self.meta["audience"]],
        ]
        table = Table(rows, colWidths=[24 * mm, 58 * mm, 24 * mm, 60 * mm])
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

    def h1(self, text):
        self.story.append(KeepTogether([Paragraph(text, self.styles["D_H1"])]))

    def h2(self, text):
        self.story.append(Paragraph(text, self.styles["D_H2"]))

    def p(self, text):
        self.story.append(Paragraph(text, self.styles["D_Body"]))

    def bullets(self, items):
        for item in items:
            self.story.append(Paragraph(f"· {item}", self.styles["D_Bullet"]))
        self.story.append(Spacer(1, 2))

    def note(self, text, label="안내"):
        content = Paragraph(f"<b>{label}</b> · {text}", self.styles["D_Note"])
        table = Table([[content]], colWidths=[166 * mm])
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), ACCENT_LIGHT),
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#c7d7fb")),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))
        self.story.append(Spacer(1, 3))
        self.story.append(table)
        self.story.append(Spacer(1, 5))

    def table(self, header, rows, widths):
        data = [[Paragraph(h, self.styles["D_CellHead"]) for h in header]]
        for row in rows:
            data.append([Paragraph(str(cell), self.styles["D_Cell"]) for cell in row])
        table = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), ACCENT),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT]),
            ("GRID", (0, 0), (-1, -1), 0.4, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        self.story.append(Spacer(1, 3))
        self.story.append(table)
        self.story.append(Spacer(1, 5))

    def build(self):
        self.doc.build(self.story)
        print(f"[doc] {self.path.name} ({self.path.stat().st_size / 1024:.1f} KB)")


# ---------------------------------------------------------------------------
# 1) 센터 이용안내 (공개)
# ---------------------------------------------------------------------------

def make_guide(styles):
    b = DocBuilder(DOCS_DIR / "01_센터_이용안내_공개.pdf", {
        "org": "서울디지털동행플라자 강동센터",
        "title": "센터 이용 안내",
        "subtitle": "운영 시간·위치·체험 공간·상시 프로그램을 한눈에 확인하세요.",
        "doc_no": "DD-GD-PUB-001",
        "access_label": "공개",
        "issued": "2026-12-01",
        "owner": "센터 운영팀",
        "kind": "이용 안내문",
        "audience": "일반 방문자",
    }, styles)
    b.title_block()

    b.h1("1. 센터 소개")
    b.p(
        "서울디지털동행플라자 강동센터는 서울시와 강동구가 함께 운영하는 디지털 역량 강화 거점입니다. "
        "2025년 12월 천호3동 공공복합청사 4층에 개관하였으며, 어르신을 비롯한 모든 지역 주민이 "
        "스마트폰, 키오스크, 인공지능(AI) 서비스를 부담 없이 배우고 직접 체험할 수 있도록 "
        "상시 체험 공간과 교육 프로그램을 함께 운영합니다."
    )
    b.p(
        "센터는 ‘배우고, 직접 해 보고, 생활에서 써 보는’ 세 단계를 기본 원칙으로 삼습니다. "
        "강의실 수업뿐 아니라 상담 데스크에서의 1:1 디지털 상담, 자유롭게 이용하는 체험존을 "
        "함께 제공하므로, 수업을 듣지 않아도 언제든 방문하여 기기를 사용해 볼 수 있습니다."
    )

    b.h1("2. 위치 및 오시는 길")
    b.p(
        "센터 위치는 서울특별시 강동구 진황도로23길 7, 천호3동 공공복합청사 4층입니다. "
        "서울디지털동행플라자 강동센터는 천호역에서 가까운 공공복합청사 안에 있으며, "
        "처음 방문하시는 분은 아래 오시는 길을 참고해 주세요."
    )
    b.bullets([
        "주소: 서울특별시 강동구 진황도로23길 7, 천호3동 공공복합청사 4층",
        "지하철: 5호선·8호선 천호역 인근 (도보 이동 가능)",
        "버스: 천호3동 공공복합청사 인근 정류장 하차",
        "청사 1층 로비 안내데스크에서 4층 센터 위치를 안내받을 수 있습니다.",
        "청사 전 층이 장애인 편의시설(BF) 인증 구역으로, 엘리베이터와 경사로를 이용할 수 있습니다.",
    ])
    b.note(
        "주차 공간이 넉넉하지 않습니다. 청사 주차장이 만차일 때는 인근 공영주차장을 이용해 주세요. "
        "단체 방문은 인원과 시간을 미리 알려 주시면 동선을 안내해 드립니다."
    )

    b.h1("3. 운영 시간")
    b.table(
        ["구분", "운영 시간", "비고"],
        [
            ["정기 운영", "월요일 ~ 토요일 09:00 ~ 18:00", "11월~2월 동절기도 동일하게 운영"],
            ["휴관", "매주 일요일, 법정 공휴일", "센터 내부 점검일은 별도 공지"],
            ["체험 접수 마감", "17:30", "마감 이후에는 신규 체험 접수 불가"],
            ["기기 정리", "17:50 ~ 18:00", "안전한 마감을 위해 협조 부탁드립니다"],
            ["상담 데스크", "평일 10:00 ~ 17:00", "12:00 ~ 13:00 점심시간 제외"],
        ],
        [26, 62, 72],
    )
    b.p(
        "프로그램 시간표에 따라 강의실 사용 시간은 달라질 수 있습니다. 강의가 진행 중인 강의실은 "
        "출입이 제한되며, 체험존은 수업과 관계없이 상시 이용할 수 있습니다."
    )

    b.h1("4. 체험 공간 안내")
    b.h2("4.1 스크린 파크골프 체험존")
    b.bullets([
        "실내 스크린을 이용한 파크골프 체험으로, 1회 30분씩 2인 1조로 이용합니다.",
        "서울시 공공서비스예약을 통한 사전 예약을 우선하며, 잔여 자리는 당일 현장 접수로 배정합니다.",
        "운동화 또는 실내화 착용을 권장하고, 부상 방지를 위해 이용 전 안전 안내를 확인해 주세요.",
    ])
    b.h2("4.2 키오스크 체험존")
    b.p(
        "무인발권기, 음식점 주문 키오스크, 병원 접수 키오스크를 실제와 같은 화면으로 연습합니다. "
        "처음 이용하는 분에게는 안내 직원이 화면 단계별로 설명해 드리며, 대기 시간이 길 경우 "
        "순번을 안내해 드립니다."
    )
    b.h2("4.3 스마트폰·AI 체험존")
    b.p(
        "스마트폰 기본 조작, 사진 촬영과 전송, 음성 비서, 생성형 AI로 그림·글 만들기 등을 "
        "자유롭게 체험할 수 있습니다. 체험용 태블릿과 스마트폰을 비치하고 있으며, 개인 기기를 "
        "가져오셔도 됩니다."
    )
    b.h2("4.4 돌봄 로봇 체험")
    b.p(
        "정서 지원형 돌봄 로봇을 1회 15분씩 체험할 수 있습니다. 로봇과의 대화, 노래, 퀴즈 기능을 "
        "직접 사용해 보며 디지털 기기와 친숙해지는 시간을 마련했습니다."
    )

    b.h1("5. 상시 프로그램")
    b.table(
        ["과정", "주요 내용", "운영 방식"],
        [
            ["디지털 입문", "스마트폰 기초, 문자·사진, 카카오톡 사용", "8회 과정, 주 1회 90분"],
            ["생활 활용", "키오스크, 병원 예약, 교통 앱, 생활 금융", "8회 과정, 주 1회 90분"],
            ["AI 활용", "생성형 AI 첫걸음, 이미지 만들기, 문서 요약", "4~8회 과정"],
            ["1:1 디지털 상담", "기기 설정, 앱 설치, 개인별 문제 해결", "평일 상담 데스크, 사전 예약"],
        ],
        [30, 84, 46],
    )
    b.bullets([
        "센터의 정규 교육 과정과 상담은 모두 무료로 운영합니다. 교재와 실습 재료비도 따로 받지 않습니다.",
        "커뮤니티 모임: 매주 수요일 2회, 금요일 2회 정규 모임을 운영합니다.",
        "특강·이벤트: 월 1회 이상 주제별 특강과 계절 이벤트를 진행하며, 일정은 센터 게시판과 홈페이지에 공지합니다.",
        "수업이 없는 시간에도 체험존과 상담 데스크를 이용할 수 있습니다.",
    ])

    b.h1("6. 예약 및 이용 방법")
    b.bullets([
        "교육 과정: 모집 공고 기간에 온라인 신청서 또는 방문 접수로 신청하며, 정원 내 선착순으로 마감합니다.",
        "체험: 당일 현장 접수로 이용할 수 있고, 스크린 파크골프는 사전 예약자를 우선 배정합니다.",
        "단체 견학: 희망일 2주 전까지 인원·목적을 알려 주시면 일정을 협의합니다.",
        "예약을 취소할 때는 이용 하루 전까지 알려 주시면 다른 이용자에게 자리를 돌려 드립니다.",
    ])

    b.h1("7. 문의")
    b.bullets([
        "대표전화: 1566-2891 (안내 멘트에 따라 3번 강동센터를 선택)",
        "방문 상담: 4층 상담 데스크 (평일 10:00 ~ 17:00)",
        "공지 확인: 센터 게시판 및 홈페이지 공지사항",
    ])

    b.h1("8. 이용 예절 및 유의사항")
    b.bullets([
        "음식물 반입은 제한되며, 음료는 뚜껑이 있는 용기만 이용해 주세요.",
        "체험을 마친 뒤에는 기기를 원래 상태로 정리하고 직원에게 알려 주세요.",
        "초등학생 이하 어린이(아이)는 보호자와 함께 이용해 주세요. 보호자 동반 없이 방문한 아이는 안내 데스크에서 안내를 받습니다.",
        "시설이나 기기가 파손되었을 때는 임의로 고치지 말고 가까운 직원에게 알려 주세요.",
        "다른 이용자를 배려해 통화는 지정된 구역에서 짧게 이용해 주세요.",
    ])
    b.note(
        "이 문서는 일반 방문자에게 공개되는 안내문입니다. 직원 전용 운영 지침과 상담 관련 내부 규정은 "
        "별도 문서로 관리되며, 센터 직원만 열람할 수 있습니다."
    )

    b.h1("9. 방문 전 확인 체크리스트")
    b.h2("방문 전")
    b.bullets([
        "운영 시간(월~토 09:00~18:00)과 휴관일을 확인합니다.",
        "스크린 파크골프는 사전 예약 여부와 이용 시간을 확인합니다.",
        "상담을 받으려면 평일 10:00~17:00 사이에 방문하고, 가능하면 미리 예약합니다.",
        "수업에 참여할 때는 스마트폰을 충전해 가져옵니다.",
    ])
    b.h2("도착 후")
    b.bullets([
        "1층 로비 안내데스크에서 4층 센터 위치를 확인합니다.",
        "상담 데스크에서 이용 목적을 말하고 안내를 받습니다.",
        "체험 기기 사용 전 안내 직원에게 사용 방법을 확인합니다.",
    ])
    b.h2("체험 후")
    b.bullets([
        "기기를 원래 상태로 정리하고 전원을 끕니다.",
        "다음 이용자를 위해 자리를 정돈합니다.",
        "불편했던 점이나 건의 사항은 상담 데스크에 알려 주세요. 다음 운영에 반영하겠습니다.",
    ])
    b.build()


# ---------------------------------------------------------------------------
# 2) 교육프로그램 FAQ (공개)
# ---------------------------------------------------------------------------

def make_faq(styles):
    b = DocBuilder(DOCS_DIR / "02_교육프로그램_FAQ_공개.pdf", {
        "org": "서울디지털동행플라자 강동센터",
        "title": "교육 프로그램 FAQ",
        "subtitle": "신청부터 수료까지, 가장 자주 묻는 질문을 정리했습니다.",
        "doc_no": "DD-GD-PUB-002",
        "access_label": "공개",
        "issued": "2026-12-01",
        "owner": "교육 운영 담당",
        "kind": "자주 묻는 질문",
        "audience": "수강 신청자·방문자",
    }, styles)
    b.title_block()

    b.h1("1. 신청과 접수")
    b.h2("Q1. 수강 신청은 어떻게 하나요?")
    b.p(
        "센터가 공지한 모집 기간에 온라인 신청서를 작성하거나 센터를 방문해 접수할 수 있습니다. "
        "정원 내 선착순으로 마감하며, 접수 순서와 잔여석은 상담 데스크에서 확인할 수 있습니다."
    )
    b.h2("Q2. 정원이 찼을 때는 어떻게 하나요?")
    b.p(
        "대기자 명단에 등록할 수 있습니다. 결원이 생기면 등록 순번대로 개별 연락드리며, "
        "1차 연락 후 24시간 안에 회신이 없으면 다음 순번으로 넘어갑니다."
    )
    b.h2("Q3. 수강료가 있나요?")
    b.p("센터에서 운영하는 모든 정규 교육 과정과 상담은 무료입니다. 교재와 실습 재료비도 따로 받지 않습니다.")
    b.h2("Q4. 무엇을 준비해야 하나요?")
    b.bullets([
        "본인 명의 스마트폰(배터리 충전 상태)과 필요 시 충전 케이블",
        "필기 도구. 교재는 수업 당일 배부합니다.",
        "수업에서 특정 앱을 사용할 경우, 첫 시간에 설치를 함께 진행합니다.",
        "태블릿 대여가 필요한 경우 신청 시 미리 요청해 주세요.",
    ])

    b.h1("2. 수업 운영")
    b.h2("Q5. 과정은 몇 회로 구성되나요?")
    b.p(
        "입문·생활 활용 과정은 8회(주 1회, 90분)이고, AI 활용과 심화 과정은 4회 또는 8회로 운영합니다. "
        "과정별 세부 일정은 모집 공고에 표시됩니다."
    )
    b.h2("Q6. 수료 기준은 어떻게 되나요?")
    b.p(
        "총 회차의 75% 이상 출석하면 수료할 수 있습니다. 8회 과정은 6회 이상 출석이 기준이며, "
        "간단한 실습 과제 1회를 함께 제출합니다. 3회 연속 무단 결석하면 다음 기수로 수강이 이월됩니다."
    )
    b.h2("Q7. 결석하면 보강할 수 있나요?")
    b.p("같은 과정의 다음 기수에서 보강할 수 있으며, 기수당 2회까지 가능합니다. 보강 신청은 상담 데스크에서 받습니다.")
    b.h2("Q8. 신청을 취소하거나 변경할 수 있나요?")
    b.p(
        "개강 3일 전까지 전화 또는 방문으로 취소할 수 있습니다. 개강 이후 중도 포기 시에는 "
        "다음 기수 우선 배정 대상으로 등록해 드립니다."
    )
    b.h2("Q9. 여러 과정을 동시에 들을 수 있나요?")
    b.p(
        "입문 과정은 1인 1강좌를 원칙으로 합니다. 수료한 뒤에는 심화 과정이나 다른 주제 과정을 "
        "이어서 신청할 수 있고, 정원에 여유가 있을 때는 추가 신청도 가능합니다."
    )

    b.h1("3. 1:1 디지털 상담과 AI 컨설턴트")
    b.h2("Q10. 개인별 상담도 받을 수 있나요?")
    b.p(
        "평일 10:00 ~ 17:00에 상담 데스크에서 1:1 디지털 상담을 받을 수 있습니다. 1회 40분 내외이며 "
        "사전 예약을 권장합니다. 스마트폰 설정, 앱 설치, 키오스크 연습, AI 활용 등 주제를 정해 "
        "신청하시면 담당 상담사가 배정됩니다."
    )
    b.h2("Q11. 상담을 반복해서 받을 수 있나요?")
    b.p(
        "가능합니다. 다만 많은 분이 이용할 수 있도록 같은 주제의 반복 상담은 2주 간격으로 안내하고, "
        "해결이 어려운 문제는 담당 상담사가 별도 시간을 잡아 드립니다."
    )

    b.h1("4. 수료 이후")
    b.h2("Q12. 수료증은 어떻게 받나요?")
    b.p("수료 기준을 충족하면 과정 종료 후 1주일 안에 모바일 수료증 또는 종이 수료증으로 발급합니다. 발급 방식은 신청 시 선택할 수 있습니다.")
    b.h2("Q13. 수료 후에도 계속 참여할 수 있나요?")
    b.p("수료자를 위한 심화 과정과 커뮤니티 모임을 운영합니다. 커뮤니티는 매주 수요일과 금요일에 정규 모임이 있으며, 관심 분야별로 소규모로 운영됩니다.")

    b.h1("5. 개인정보와 촬영")
    b.h2("Q14. 수업 중 사진 촬영을 하나요?")
    b.p(
        "수업 기록을 위해 사진을 촬영할 수 있으며, 촬영 전에 동의를 받습니다. 얼굴이 드러나는 사진을 "
        "홍보물이나 누리집에 게시할 때는 별도의 동의를 다시 받고, 동의하지 않은 분은 촬영 대상에서 제외합니다."
    )
    b.h2("Q15. 신청할 때 어떤 정보를 수집하나요?")
    b.p(
        "이름, 연락처, 생년월일(연령 확인), 신청 과정만 수집합니다. 수집한 정보는 수강 관리 목적으로만 "
        "사용하고, 보유 기간이 지나면 파기합니다. 자세한 내용은 신청서의 개인정보 수집·이용 동의 항목에서 "
        "확인할 수 있습니다."
    )

    b.h1("6. 그 밖에 자주 묻는 질문")
    b.h2("Q16. 주차할 수 있나요?")
    b.p("청사 주차장을 이용할 수 있으나 자리가 많지 않습니다. 만차일 때는 인근 공영주차장을 이용해 주세요.")
    b.h2("Q17. 보호자나 가족이 함께 들어도 되나요?")
    b.p(
        "보조가 필요한 경우 보호자 동반이 가능합니다. 다만 수업 진행에 방해가 되지 않도록 자리 배치를 "
        "조정하며, 필요하면 직원이 안내해 드립니다."
    )
    b.h2("Q18. 강동구 구민정보화교육과는 무엇이 다른가요?")
    b.p(
        "강동구청이 주관하는 구민정보화교육은 센터 강의실을 대관해 운영하는 별도 과정입니다. 신청과 접수는 "
        "강동구청 안내 채널에서 진행하며, 센터에서는 접수하지 않습니다. 센터 자체 과정은 센터 공지로 모집합니다."
    )
    b.note(
        "문의: 대표전화 1566-2891(안내 3번 강동센터) 또는 4층 상담 데스크. "
        "공지된 일정은 사정에 따라 변경될 수 있으며, 변경 시 개별 안내드립니다."
    )
    b.build()


# ---------------------------------------------------------------------------
# 3) 직원용 내부 운영 지침 (직원 전용)
# ---------------------------------------------------------------------------

def make_internal(styles):
    b = DocBuilder(DOCS_DIR / "03_직원용_내부운영지침_비공개.pdf", {
        "org": "서울디지털동행플라자 강동센터",
        "title": "직원용 내부 운영 지침",
        "subtitle": "개·폐점, 비상 대응, 기기 점검, 개인정보 보호 절차를 정리한 내부 문서입니다.",
        "doc_no": "DD-GD-INT-003",
        "access_label": "직원 전용 (비공개)",
        "issued": "2026-12-01",
        "owner": "센터장",
        "kind": "내부 운영 지침",
        "audience": "센터 상주 직원",
    }, styles)
    b.title_block()

    b.h1("1. 목적과 적용 범위")
    b.p(
        "이 지침은 서울디지털동행플라자 강동센터에 상주하는 직원(센터장, 매니저, 상담·운영 담당)이 "
        "일상 운영에서 따라야 하는 절차를 정리한 내부 문서입니다. 방문자와 교육생에게 배포하거나 "
        "외부로 공유하지 않으며, 열람 요청이 있을 때는 센터장의 승인 없이 제공하지 않습니다."
    )
    b.p(
        "지침에 정한 절차와 실제 상황이 다를 때는 안전과 개인정보 보호를 우선하여 판단하고, "
        "조치 후 센터장에게 보고합니다. 지침은 운영 상황에 따라 개정될 수 있으며, 개정 시 전 직원에게 공지합니다."
    )

    b.h1("2. 일일 개점·폐점 절차")
    b.h2("2.1 개점 준비 (09:00 30분 전)")
    b.bullets([
        "전원·조명·냉난방을 켜고 실내 온도와 공기 상태를 확인합니다.",
        "체험 기기(스크린 파크골프, 키오스크, 태블릿, 돌봄 로봇)의 전원과 동작을 확인합니다.",
        "무선 인터넷과 업무용 네트워크 접속 상태를 점검합니다.",
        "안내물, 대기석, 상담 데스크 서류와 안내 배지를 정돈합니다.",
        "전일 인수인계 노트에서 미종결 사항(기기 고장, 예약 변동, 민원)을 확인합니다.",
        "개점 준비 체크리스트에 확인 결과를 기록하고 담당자 이름을 남깁니다.",
    ])
    b.h2("2.2 폐점 절차 (18:00 이후)")
    b.bullets([
        "방문자에게 폐관 시간을 안내하고 퇴장을 돕습니다.",
        "당일 방문 인원과 교육 인원을 집계해 18:30까지 마감합니다.",
        "체험 기기 전원을 끄고 커버를 씌우며, 파손·분실 여부를 확인합니다.",
        "분실물을 확인해 보관함에 등록합니다.",
        "창문·출입문 시건 장치와 CCTV 녹화 상태를 확인합니다.",
        "마감 체크리스트를 기록합니다. 집계가 누락된 경우 다음 날 오전에 보정하고 사유를 함께 적습니다.",
    ])

    b.h1("3. 비상 상황 대응 절차")
    b.h2("3.1 공통 원칙")
    b.p(
        "비상 상황에서는 사람의 안전을 최우선으로 합니다. 상황을 인지한 직원은 즉시 주변에 알리고, "
        "1차 조치 후 센터장(부재 시 당직 매니저)에게 보고합니다. 역할은 총괄(센터장), 현장 안내(매니저), "
        "기록(상담 데스크)으로 나누며, 모든 상황은 발생 시각·경과·조치 내용을 기록으로 남깁니다."
    )
    b.h2("3.2 응급 환자 발생")
    b.bullets([
        "의식과 호흡을 확인하고, 필요하면 즉시 119에 신고합니다.",
        "청사 상황실에 알리고 엘리베이터를 응급 이송용으로 확보합니다.",
        "자동심장충격기(AED)는 4층 안내데스크 옆에 있으며, 안내 방송으로 위치를 알립니다.",
        "환자를 함부로 이동시키지 말고, 보호자 또는 가족에게 연락합니다.",
        "의료진 도착 후 상황을 인계하고 발생 경위를 기록합니다.",
    ])
    b.h2("3.3 화재·정전")
    b.bullets([
        "화재가 발생하면 화재 수신반과 경보를 확인하고, 방문자를 계단으로 대피시킵니다(엘리베이터 사용 금지).",
        "119 신고와 동시에 청사 상황실에 알리고, 대피 인원을 확인합니다.",
        "정전 시에는 비상 조명을 켜고, 기기 전원을 차단해 복전 시 손상을 막습니다.",
        "상황 종료 후 시설과 기기를 점검하고, 재개 시간을 방문자에게 안내합니다.",
    ])
    b.h2("3.4 민원·폭언 대응")
    b.bullets([
        "먼저 진정을 유도하고, 가능하면 2인 1조로 응대합니다.",
        "촬영·녹음이 진행 중이면 중단을 정중히 요청하고, 응대 내용은 사실만 기록합니다.",
        "신체적 위협이나 지속적인 폭언이 있으면 112 신고와 상황실 보고를 진행합니다.",
        "상담 기록에는 감정적 표현 없이 상황과 조치만 남기고, 필요 시 센터장이 사후 안내를 맡습니다.",
    ])
    b.h2("3.5 시스템·네트워크 장애")
    b.p(
        "문서 도우미, 예약 시스템, 무선 인터넷에 장애가 생기면 수기 안내로 전환하고, 복구 예상 시간을 "
        "안내문으로 게시합니다. 30분 이상 지속되면 본부 담당자에게 연락하고, 방문자에게 대안(현장 접수, "
        "전화 예약)을 안내합니다."
    )

    b.h1("4. 기기 점검과 고장 보고")
    b.h2("4.1 정기 점검")
    b.p(
        "일일 점검은 개점 전 30분에 주요 체험 기기의 동작과 네트워크를 확인합니다. "
        "주간 점검은 매주 토요일 17:00에 시설·기기·안전 설비를 종합 점검하고 결과를 보고하며, "
        "월간 점검은 월말에 소모품과 비품 재고, 기기 이력을 정리합니다."
    )
    b.table(
        ["구분", "시기", "점검 내용"],
        [
            ["일일 점검", "개점 전 30분", "주요 체험 기기 6종 동작, 네트워크, 안전 설비"],
            ["주간 점검", "매주 토요일 17:00", "시설·기기·안전 설비 종합 점검 및 보고"],
            ["월간 점검", "월말", "소모품 교체, 비품 재고, 기기 이력 정리"],
        ],
        [26, 38, 96],
    )
    b.h2("4.2 고장 접수 3단계")
    b.bullets([
        "① 증상 기록: 기기명, 발생 시각, 화면 문구, 재현 여부를 적습니다.",
        "② 사진 첨부: 기기 전체와 오류 화면을 촬영해 함께 첨부합니다.",
        "③ 이력 등록: 기기 고장 이력에 증상·조치·담당·상태(진행/완료)를 등록합니다.",
    ])
    b.h2("4.3 수리 요청과 승인")
    b.p(
        "외부 수리는 센터장의 승인 후 진행하며, 견적과 수리 범위를 함께 기록합니다. 일정 금액 이상의 "
        "수리는 본부 시설 담당과 협의합니다. 임의로 기기를 분해하거나 부품을 교체하지 않습니다."
    )
    b.h2("4.4 미종결 건 관리")
    b.p(
        "접수 후 3일이 지나도록 조치가 없는 건은 주간 점검 때 다시 확인하고, 2주 이상 지연되면 "
        "본부에 보고합니다. 수리 기기는 반환 일정을 확인해 이력 상태를 완료로 갱신합니다."
    )

    b.h1("5. 개인정보·상담 보안 수칙")
    b.h2("5.1 수집 최소화")
    b.p(
        "상담과 접수에 필요한 최소한의 정보만 받습니다. 주민등록번호, 계좌번호, 카드번호 등 민감한 "
        "정보는 수집하지 않으며, 필요하다는 요청이 있어도 담당자 확인 없이 받지 않습니다."
    )
    b.h2("5.2 접근 권한")
    b.p(
        "상담 기록과 신청서는 센터장과 매니저가 열람할 수 있고, 상담 담당자는 본인이 처리한 건만 "
        "열람합니다. 교육생 명단은 업무 목적 외에는 조회하지 않습니다."
    )
    b.h2("5.3 보관과 파기")
    b.bullets([
        "상담 기록은 3년, 신청서는 1년 보관 후 파기합니다.",
        "파기할 때는 종이는 파쇄하고, 전자 파일은 복구할 수 없는 방식으로 삭제합니다.",
        "파기 일시와 대상, 담당자를 파기 대장에 기록합니다.",
    ])
    b.h2("5.4 외부 반출 금지")
    b.p(
        "교육생 명단, 연락처, 상담 내용은 개인 메일·개인 메신저·이동식 저장장치로 반출하지 않습니다. "
        "업무상 공유가 필요하면 센터장 승인 후 기관 공용 폴더에서 권한을 부여해 공유합니다."
    )
    b.h2("5.5 사진·영상 촬영")
    b.p(
        "촬영은 동의를 받은 경우에만 진행하고, 얼굴이 드러나는 자료를 외부에 게시할 때는 별도 동의를 "
        "받습니다. 촬영 거부 의사가 있는 방문자는 촬영 대상에서 제외하고, 동의 철회 요청이 있으면 "
        "지체 없이 삭제합니다."
    )
    b.h2("5.6 CCTV 운영")
    b.bullets([
        "영상 열람은 사유와 시간을 기록하고 2인 이상이 참석합니다.",
        "공개된 다중이용시설의 특성상 음성 녹음 기능은 사용하지 않습니다.",
        "열람 결과는 외부에 제공하지 않으며, 수사기관의 요청은 본부를 통해 처리합니다.",
    ])
    b.h2("5.7 AI 도구 사용")
    b.p(
        "외부 AI 서비스에 교육생 이름, 연락처, 상담 내용 등 개인정보를 입력하지 않습니다. 센터 문서를 "
        "요약·검색할 때는 기관이 승인한 도구만 사용하고, 답변은 참고 자료로만 활용합니다."
    )

    b.h1("6. 문서와 자료 관리")
    b.bullets([
        "문서 등급은 공개, 내부, 직원 전용으로 구분하며, 직원 전용 문서는 출력·복사하지 않습니다(필요 시 센터장 승인).",
        "일일 집계는 18:30까지, 주간 보고는 토요일 17:00까지, 월간 보고는 말일까지 제출합니다.",
        "문서 도우미의 답변은 검색된 문서를 근거로 한 참고 자료이며, 대외 안내와 최종 판단은 담당자가 책임집니다.",
        "문서 버전이 바뀌면 이전 파일을 덮어쓰지 말고 새 버전으로 보관해 이력을 남깁니다.",
    ])

    b.h1("7. 시설·편의시설 유지 관리")
    b.bullets([
        "점자블록, 점자 안내판, 유도 동선 위에 물건을 쌓거나 가리지 않습니다.",
        "파티션과 고정 집기의 위치를 바꿀 때는 청사·인증기관과 사전 협의합니다.",
        "시설 파손을 발견하면 즉시 보고하고, 임의로 보수하지 않습니다.",
        "비상구와 소화기 주변은 항상 비워 둡니다.",
    ])

    b.h1("8. 인수인계와 근무")
    b.bullets([
        "인수인계 노트에 미종결 민원, 기기 고장, 예약 변동, 특이사항을 적고 다음 근무자에게 전달합니다.",
        "휴게 시간에도 상담 데스크에 상시 1명을 배치합니다.",
        "수업 중 기기 오류가 발생하면 강사가 우선 조치하고, 해결이 어려우면 매니저를 호출합니다.",
        "개인 사정으로 근무 일정을 바꿀 때는 최소 3일 전에 센터장에게 알리고 대체 인력을 확인합니다.",
    ])
    b.h1("9. 부록 · 상황별 첫 조치 요약")
    b.table(
        ["상황", "즉시 조치", "보고", "기록"],
        [
            ["응급 환자", "의식·호흡 확인, 119 신고, AED 확보", "센터장·청사 상황실", "발생 경위·조치 내용"],
            ["화재·정전", "계단 대피 유도, 119 신고, 기기 전원 차단", "센터장·청사 상황실", "대피 인원·복구 시간"],
            ["민원·폭언", "2인 1조 응대, 촬영·녹음 중단 요청", "센터장 (위협 시 112)", "사실만 기록"],
            ["기기 고장", "증상·발생 시각 기록, 사진 촬영", "매니저 → 센터장", "기기 고장 이력 등록"],
            ["개인정보 요청", "본인 확인, 동의 범위 확인", "센터장 승인 후 처리", "처리 대장 기록"],
            ["문서 도우미 오류", "수기 안내로 전환, 복구 시간 안내", "본부 담당자(30분 이상)", "장애 시간·대응"],
        ],
        [24, 62, 40, 34],
    )
    b.note(
        "이 문서는 직원 전용입니다. 문서 도우미에서도 ‘센터 직원’ 역할로만 검색되며, 일반 방문자 질문에는 "
        "내용이 제공되지 않습니다. 실제 개인정보, 연락처, 계정 정보는 이 지침에 기재하지 않습니다."
    )
    b.build()


def main():
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    register_font()
    styles = build_styles()
    make_guide(styles)
    make_faq(styles)
    make_internal(styles)
    print("완료: docs/ 폴더의 PDF 3종을 확인하세요.")


if __name__ == "__main__":
    main()
