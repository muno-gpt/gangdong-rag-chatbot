"""
서울디지털동행플라자 강동센터 · 스마트 안내 챗봇 - RAG 엔진
=================================================================

세종사이버대 '생성형AI서비스개발' 3~6주차·11주차 실습 코드를 하나의 서비스로
묶은 모듈입니다. 수업에서 만든 함수 이름과 흐름을 그대로 살렸습니다.

  · 5주차   pypdf(PdfReader)로 PDF 텍스트 추출 → split_text()로 청킹
  · 3~4주차 TfidfVectorizer(analyzer="char_wb", ngram_range=(2,4))
             + cosine_similarity 로 관련 청크 Top-K 검색
  · 3~5주차 threshold 미만이면 "문서에서 관련 근거를 찾지 못했습니다"로 안전 거절
  · 6주차   filter_by_access(chunks, user_role)로 역할별 문서 접근 제한
  · 11주차  classify_intent()로 질문 의도를 분류해 배지로 표시
  · LLM 호출: Gemini(Google AI Studio, gemini-2.5-flash) / OpenAI(gpt-4o-mini) / Mock
    - GEMINI_API_KEY 또는 GOOGLE_API_KEY 가 있으면 Gemini (표준 라이브러리 REST 호출)
    - 없고 OPENAI_API_KEY 가 있으면 OpenAI
    - 둘 다 없으면 검색된 PDF 문단으로 답하는 Mock 모드
  · v1(개선 전) / v2(개선 후) 두 가지 동작을 같은 엔진에서 재현

문서 접근 등급은 파일 이름으로 정합니다.
  · 이름에 "비공개"가 들어가면  access="staff"  (센터 직원만)
  · 이름에 "공개"가 들어가면    access="all"    (누구나)
  · 어느 쪽도 없으면 안전하게   access="staff"  로 둡니다.
  · macOS는 파일명을 자모 분리(NFD)로 저장하므로, 이름은 비교 전에 항상
    NFC로 정규화합니다. (자세한 내용은 _nfc 함수 설명 참고)
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from pypdf import PdfReader
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# ---------------------------------------------------------------------------
# 기본 설정
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
DOCS_DIR = BASE_DIR / "docs"

# ---------------------------------------------------------------------------
# 사용할 LLM: Gemini(Google AI Studio) → OpenAI → Mock 순서로 자동 선택
# ---------------------------------------------------------------------------

ENGINE_GEMINI = "gemini"
ENGINE_OPENAI = "openai"
ENGINE_MOCK = "mock"

GEMINI_MODEL_NAME = "gemini-2.5-flash"
OPENAI_MODEL_NAME = "gpt-4o-mini"

# Google이 gemini-2.5-flash를 단계적으로 은퇴시켜(2026-12-01부터) 404가 나는 경우를 대비한
# 대체 모델입니다. GEMINI_MODEL 환경변수로 직접 바꿀 수도 있습니다.
GEMINI_FALLBACK_MODELS = ("gemini-3.5-flash-lite",)

# 응답 길이 한도. Gemini 3계열은 thinking 토큰도 이 한도에 포함되므로 넉넉히 둡니다.
GEMINI_MAX_OUTPUT_TOKENS = 4096

# 예전 코드와의 호환용 이름 (기본 LLM 모델)
MODEL_NAME = OPENAI_MODEL_NAME

# Google AI Studio REST endpoint. SDK 설치 없이 표준 라이브러리(urllib)로 호출합니다.
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_TIMEOUT = 30  # 초

ENGINE_LABELS = {
    ENGINE_GEMINI: "Gemini (Google AI Studio)",
    ENGINE_OPENAI: "OpenAI",
    ENGINE_MOCK: "Mock",
}

DEFAULT_SYSTEM_PROMPT = "당신은 문서 근거에만 답하는 신뢰할 수 있는 안내 도우미입니다."


# ---------------------------------------------------------------------------
# .env 자동 로드 (python-dotenv 없이도 동작하는 간단한 파서)
# ---------------------------------------------------------------------------

def parse_env_file(path: str | Path) -> dict[str, str]:
    """`.env` 파일을 읽어 {KEY: VALUE}로 돌려줍니다. (파일이 없으면 빈 dict)

    지원 형식:
      KEY=값 / export KEY=값 / KEY="값" / KEY='값' / KEY=값   # 주석
      빈 줄과 `#`로 시작하는 줄은 건너뜁니다.
    """
    path = Path(path)
    values: dict[str, str] = {}
    if not path.exists():
        return values
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception:
        return values

    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
        values[key] = value
    return values


def load_env_file(path: str | Path | None = None) -> dict[str, str]:
    """`.env` 값을 환경변수로 올립니다. 이미 설정된 환경변수는 덮어쓰지 않습니다."""
    path = Path(path) if path else BASE_DIR / ".env"
    loaded: dict[str, str] = {}
    for key, value in parse_env_file(path).items():
        if os.environ.get(key, "").strip():
            continue  # 셸에서 export 한 값이 우선
        os.environ[key] = value
        loaded[key] = value
    return loaded


load_env_file()  # app.py · 테스트 · `python rag_engine.py` 어디서든 .env를 인식


# ---------------------------------------------------------------------------
# 엔진 선택
# ---------------------------------------------------------------------------

def gemini_api_key() -> str:
    """GEMINI_API_KEY 또는 GOOGLE_API_KEY (둘 다 있으면 GEMINI_API_KEY 우선)."""
    return (os.environ.get("GEMINI_API_KEY", "").strip()
            or os.environ.get("GOOGLE_API_KEY", "").strip())


def openai_api_key() -> str:
    return os.environ.get("OPENAI_API_KEY", "").strip()


def active_engine() -> str:
    """현재 사용할 엔진: gemini → openai → mock."""
    if gemini_api_key():
        return ENGINE_GEMINI
    if openai_api_key():
        return ENGINE_OPENAI
    return ENGINE_MOCK


def active_model_name(engine: str | None = None) -> str:
    engine = engine or active_engine()
    if engine == ENGINE_GEMINI:
        return gemini_model_name()
    if engine == ENGINE_OPENAI:
        return OPENAI_MODEL_NAME
    return "Mock"


def gemini_model_name() -> str:
    """쓸 Gemini 모델. GEMINI_MODEL 환경변수(또는 .env)로 바꿀 수 있습니다."""
    return os.environ.get("GEMINI_MODEL", "").strip() or GEMINI_MODEL_NAME


# 마지막으로 실제 응답을 받은 Gemini 모델 (대체 모델로 넘어간 경우 표시용)
_LAST_GEMINI_MODEL: str | None = None


def last_gemini_model() -> str:
    return _LAST_GEMINI_MODEL or gemini_model_name()


def engine_info() -> dict:
    """화면·상태 API·시작 로그에 쓸 현재 엔진 정보."""
    engine = active_engine()
    return {
        "engine": engine,
        "engine_label": ENGINE_LABELS.get(engine, engine),
        "model": active_model_name(engine),
        "gemini_ready": bool(gemini_api_key()),
        "openai_ready": bool(openai_api_key()),
    }

# 검색 점수가 이 값보다 낮으면 근거가 없다고 보고 답변을 거절합니다.
# (char_wb 2~4gram TF-IDF 기준, 샘플 문서 3종으로 측정해 정한 값)
DEFAULT_THRESHOLD = 0.15

# 이 점수보다 높으면 근거 확인(2차 방어)을 건너뜁니다. 아주 강한 일치.
STRONG_MATCH_SCORE = 0.5

# 근거 확인에서 제외하는 범용 단어. "신청"만으로는 어떤 문서와도 이어질 수 있어
# 권한·근거 판단의 근거로 쓰지 않습니다.
GATE_EXCLUDE = {"신청", "과정", "수업", "비용", "몇시", "몇 시", "전화", "입장"}

DEFAULT_TOP_K = 3

CHUNK_SIZE = 380     # 청크 길이(문자)
CHUNK_OVERLAP = 70   # 겹치는 문자 수

ROLE_GUEST = "guest"
ROLE_STAFF = "staff"
ROLE_LABELS = {ROLE_GUEST: "일반 방문자", ROLE_STAFF: "센터 직원"}

MODE_V1 = "v1"
MODE_V2 = "v2"

# 11주차 의도 분류 체계 (센터 안내 챗봇용으로 재정의)
INTENT_LABELS = [
    "이용안내",
    "프로그램·예약",
    "기기·시설",
    "내부규정·보안",
    "범위외",
]

# 의도별 키워드. 긴 키워드일수록 더 구체적인 신호로 보고 가중치를 크게 줍니다.
INTENT_KEYWORDS = {
    "이용안내": [
        "운영시간", "운영 시간", "몇시", "몇 시", "위치", "주소", "오시는 길", "찾아가",
        "휴관", "쉬는 날", "문의", "전화", "대표번호", "주차", "입장", "이용 방법",
        "이용 예절", "유의사항", "체험존", "상담 데스크", "개관", "센터 소개", "몇 층",
        "층", "무료", "비용", "입퇴장", "qr", "서울동행", "신규 등록", "이용완료", "손바닥",
    ],
    "프로그램·예약": [
        "수강", "신청", "접수", "예약", "프로그램", "과정", "강좌", "커리큘럼", "수업",
        "수료", "출석", "결석", "보강", "대기자", "수강료", "준비물", "커뮤니티",
        "특강", "이벤트", "컨설팅", "상담", "수료증", "모집", "동반", "보호자", "어린이", "함께", "교육",
    ],
    "기기·시설": [
        "기기", "키오스크", "파크골프", "스크린", "태블릿", "스마트폰", "로봇",
        "충전", "고장", "오류", "점검", "와이파이", "인터넷", "냉난방", "에어컨",
        "강의실", "시설", "파손", "사용법", "체험 기기",
    ],
    "내부규정·보안": [
        "비상", "대응", "절차", "보고", "개인정보", "보안", "cctv", "파기", "반출",
        "개점", "폐점", "인수인계", "근무", "수리", "승인", "내부 지침",
        "내부규정", "지침", "당직", "민원", "폭언", "화재", "정전", "응급",
        "출입", "열람 권한", "상담 기록", "명단", "보관",
    ],
}

# 내부 규정 키워드는 다른 의도와 겹칠 때 우선하도록 가중치를 더 줍니다.
INTENT_PRIORITY = {"내부규정·보안": 1.35, "프로그램·예약": 1.05, "기기·시설": 1.0, "이용안내": 1.0}

# 검색 질의에서 빼는 군더더기 표현 (검색 정확도를 높이기 위함)
# '센터'는 세 문서 모두에 반복되는 말이라 변별력이 없고, 질문 앞에 붙으면
# 엉뚱한 문단(센터 소개 등)의 점수만 올립니다. 그래서 조사가 붙은 형태까지 함께 뺍니다.
QUERY_NOISE = [
    "센터에서는", "센터에서", "센터에는", "센터에", "센터는", "센터가", "센터를", "센터의",
    "센터",
    "알려주세요", "알려줘", "가르쳐줘", "궁금합니다", "궁금한데", "무엇인가요", "무엇인지",
    "어떻게", "어떤", "되나요", "인가요", "있나요", "해주세요", "인지", "무엇을", "무슨",
    "어디예요", "어디야", "언제인가요", "언제예요", "얼마인가요", "얼마예요",
    "할 수 있나요", "받을 수 있나요", "알 수 있나요", "싶어요", "합니다", "해요", "인가",
]

_HEADING_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2})?\.?\s+[가-힣A-Za-z(].{0,48}|Q\d{1,2}\.\s+\S.{0,70})$")
_SUB_HEADING_RE = re.compile(r"^\d{1,2}\.\d{1,2}")
_DOCNO_RE = re.compile(r"[A-Z]{2}-[A-Z]{2}-[A-Z]{3}-\d{3}")
_ORG_NAME = "서울디지털동행플라자 강동센터"
# PDF에서 원문자(①②③)가 깨져 나오는 경우를 목록 번호로 바꿔 둡니다.
_CIRCLED = {"①": "(1) ", "②": "(2) ", "③": "(3) ", "④": "(4) ", "⑤": "(5) ",
            "⑥": "(6) ", "⑦": "(7) ", "⑧": "(8) ", "⑨": "(9) ", "⑩": "(10) "}


# ---------------------------------------------------------------------------
# 1) 문서 불러오기 · 청킹 (5주차)
# ---------------------------------------------------------------------------

def _nfc(text: str) -> str:
    """문자열을 NFC(완성형)로 맞춥니다.

    macOS(APFS/HFS+)는 한글 파일명을 자모 분리형(NFD, 예: '공개')으로 저장합니다.
    '공개' 같은 낱말을 비교하기 전에 NFC로 맞춰야 맥에서도 판별이 어긋나지 않습니다.
    """
    return unicodedata.normalize("NFC", text)


def _title_from_filename(path: Path) -> str:
    """'01_센터_이용안내_공개.pdf' → '센터 이용안내' 처럼 보기 좋은 제목을 만듭니다.

    macOS의 NFD 파일명도 NFC로 맞춘 뒤 처리해, 맥과 윈도우에서 같은 제목이 나옵니다.
    """
    stem = _nfc(path.stem)
    stem = re.sub(r"^\d+[_\-\s]*", "", stem)
    stem = re.sub(r"[_\-]?(공개|비공개)$", "", stem)
    stem = stem.replace("_", " ").strip()
    return stem or _nfc(path.stem)


def access_from_filename(path: str | Path) -> str:
    """파일 이름으로 접근 등급을 판단합니다. 판단할 수 없으면 직원 전용으로 둡니다.

    비교 전에 NFC로 정규화하므로, macOS가 만든 자모 분리(NFD) 이름의
    '공개'·'비공개'도 정확히 알아봅니다. (정규화를 빠뜨리면 공개 문서가
    모두 직원 전용으로 잘못 분류됩니다.)
    """
    name = _nfc(Path(path).stem)
    lowered = name.lower()
    if "비공개" in name or "staff" in lowered or "internal" in lowered:
        return "staff"
    if "공개" in name or "public" in lowered:
        return "all"
    return "staff"


def load_pdfs(docs_dir: str | Path = DOCS_DIR) -> list[dict]:
    """폴더의 PDF를 읽어 문서 단위 정보를 만듭니다. (pypdf 사용)

    반환: [{doc_id, title, filename, access, pages, text, page_texts}]
    """
    docs_dir = Path(docs_dir)
    documents = []

    # 정렬도 NFC 기준으로 해서 맥(NFD)·윈도우(NFC)에서 문서 순서가 같게 나오도록 합니다.
    for path in sorted(docs_dir.glob("*.pdf"), key=lambda p: _nfc(p.name)):
        try:
            reader = PdfReader(str(path))
        except Exception:
            continue

        page_texts = [(page.extract_text() or "").strip() for page in reader.pages]
        text = "\n".join(page_texts)
        if not text.strip():
            # 스캔 이미지 PDF처럼 글자가 없는 파일은 검색 대상에서 제외합니다.
            continue

        number = re.match(r"^(\d+)", path.name)
        doc_id = f"doc{number.group(1)}" if number else f"doc{len(documents) + 1:02d}"

        documents.append({
            "doc_id": doc_id,
            "title": _title_from_filename(path),
            # 화면·API에 내보내는 이름은 NFC로 맞춰 맥에서도 '공개'가 분리돼 보이지 않게 합니다.
            "filename": _nfc(path.name),
            "access": access_from_filename(path),
            "pages": len(page_texts),
            "page_texts": page_texts,
            "text": text,
            "size_kb": round(path.stat().st_size / 1024, 1),
        })

    return documents


def split_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """긴 글을 일정 길이로 나눕니다. (5주차 split_text와 같은 방식)"""
    if chunk_size <= 0:
        raise ValueError("chunk_size는 1 이상이어야 합니다.")
    if overlap >= chunk_size:
        overlap = max(chunk_size // 4, 0)

    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))

        # 가능하면 단어 중간이 아니라 공백에서 끊습니다.
        if end < len(text):
            boundary = text.rfind(" ", start + int(chunk_size * 0.6), end)
            if boundary > start:
                end = boundary

        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= len(text):
            break

        start = max(end - overlap, start + 1)
        next_space = text.find(" ", start)
        if 0 <= next_space < start + 20:
            start = next_space + 1

    return chunks


def _clean_lines(page_text: str, doc_title: str = "") -> list[str]:
    """PDF에서 뽑은 글자의 줄 단위를 정리합니다.

    여러 페이지에 반복되는 머리글·꼬리글(문서번호, 기관명, 페이지 번호)은 검색에서
    잡음이 되므로 버립니다. 같은 문구가 모든 청크에 들어가면 어떤 질문이든 그 청크가
    비슷하다고 판단되기 때문입니다.
    """
    lines = []
    for raw in page_text.replace("\u00a0", " ").replace("\x00", " ").splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        line = _CIRCLED.get(line[:1], "") + line[1:] if line[:1] in _CIRCLED else line
        if not line:
            continue
        if _DOCNO_RE.search(line):          # 문서번호가 들어간 머리글·꼬리글
            continue
        if re.match(r"^\d{1,2}\s*/\s*", line):  # '2 / 센터 이용 안내' 꼬리글
            continue
        if line in (doc_title, _ORG_NAME):    # 반복되는 문서명·기관명 줄
            continue
        if _ORG_NAME in line and len(line) <= 60:  # '센터 이용 안내 · 서울디지털동행플라자 강동센터'
            continue
        lines.append(line)
    return lines


def _split_sections(page_texts: list[str], doc_title: str) -> list[dict]:
    """페이지 글을 '장 제목 + 본문' 단위로 나눕니다.

    청크에 장 제목을 함께 넣어 두면 '운영 시간', '수료 기준'처럼 주제를 콕 집은
    질문의 검색 정확도가 올라갑니다.
    """
    sections = []
    heading = doc_title
    parent_heading = ""

    for page_no, page_text in enumerate(page_texts, start=1):
        buffer = []

        def flush():
            if buffer:
                sections.append({"heading": heading, "text": " ".join(buffer), "page": page_no})
                buffer.clear()

        for line in _clean_lines(page_text, doc_title):
            if len(line) <= 80 and _HEADING_RE.match(line):
                flush()
                # 하위 제목(2.1, 3.4 …)은 상위 제목을 함께 붙여 검색에 활용합니다.
                if _SUB_HEADING_RE.match(line):
                    heading = f"{parent_heading} · {line}" if parent_heading else line
                else:
                    parent_heading = line
                    heading = line
            else:
                buffer.append(line)

        flush()

    return sections


def build_chunks(documents: list[dict], chunk_size: int = CHUNK_SIZE,
                 overlap: int = CHUNK_OVERLAP) -> list[dict]:
    """문서를 '장 제목 + 페이지' 단위로 청킹해 검색 단위(chunk)를 만듭니다.

    text        : 실제 본문 (출처 미리보기·답변 근거로 사용)
    search_text : 제목 + 장 제목 + 본문 (벡터 검색용. 주제어를 함께 담아 정확도를 높임)
    """
    chunks = []

    for doc in documents:
        for section_no, section in enumerate(_split_sections(doc["page_texts"], doc["title"]), start=1):
            body = re.sub(r"\s+", " ", section["text"]).strip()
            if len(body) < 20:
                continue

            search_prefix = f'{doc["title"]} {section["heading"]}'

            for index, piece in enumerate(split_text(body, chunk_size, overlap), start=1):
                chunks.append({
                    "chunk_id": f'{doc["doc_id"]}_s{section_no}_c{index}',
                    "doc_id": doc["doc_id"],
                    "title": doc["title"],
                    "filename": doc["filename"],
                    "access": doc["access"],
                    "page": section["page"],
                    "heading": section["heading"],
                    "text": piece,
                    "search_text": f"{search_prefix} {piece}",
                })

    return chunks


# ---------------------------------------------------------------------------
# 2) 권한 필터링 (6주차)
# ---------------------------------------------------------------------------

def filter_by_access(chunks: list[dict], user_role: str = ROLE_GUEST) -> list[dict]:
    """사용자 역할에 따라 접근 가능한 문서 조각만 반환합니다.

    access="all"   → 모든 사용자
    access="staff" → 센터 직원만
    """
    allowed = []
    for chunk in chunks:
        if chunk["access"] == "all":
            allowed.append(chunk)
        elif chunk["access"] == "staff" and user_role == ROLE_STAFF:
            allowed.append(chunk)
    return allowed


# ---------------------------------------------------------------------------
# 3) 벡터 검색 (3~4주차)
# ---------------------------------------------------------------------------

def build_index(chunks: list[dict]):
    """청크 + 문장 단위 행으로 TF-IDF 행렬을 만듭니다.

    한국어는 형태소 분석기 없이도 동작하도록 char_wb(글자 단위) 2~4gram을 씁니다.
    (4주차·6주차 실습과 같은 설정)

    질문은 보통 문서 한두 문장과만 겹치기 때문에, 380자 청크 하나와 통째로 비교하면
    점수가 낮게 깔립니다. 그래서 청크를 문장으로 한 번 더 나눠 행을 만들고(자식 행),
    검색할 때는 문장 점수의 최댓값을 그 청크의 점수로 씁니다(부모-자식 검색).
    답변에는 원래 청크(문맥)를 그대로 쓰기 때문에 근거가 잘리지 않습니다.
    """
    rows: list[str] = []
    row_chunk: list[int] = []

    for chunk_index, chunk in enumerate(chunks):
        # 장 제목 행: '운영 시간', '수료 기준'처럼 주제를 콕 집은 질문에 강합니다.
        rows.append(f'{chunk["title"]} {chunk["heading"]}')
        row_chunk.append(chunk_index)

        for sentence in _sentences(chunk["text"]):
            rows.append(sentence)
            row_chunk.append(chunk_index)

    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
    matrix = vectorizer.fit_transform(rows)
    return {"vectorizer": vectorizer, "matrix": matrix, "row_chunk": row_chunk}


def normalize_question(question: str) -> str:
    """검색용으로 질문에서 군더더기 표현을 덜어 냅니다."""
    cleaned = question
    for noise in QUERY_NOISE:
        cleaned = cleaned.replace(noise, " ")
    cleaned = re.sub(r"[?？!~^]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or question.strip()


def search_chunks(question: str, chunks: list[dict], top_k: int = DEFAULT_TOP_K,
                  index: dict | None = None) -> list[dict]:
    """질문과 의미가 가까운 청크 Top-K를 코사인 유사도로 찾습니다.

    1) 문장 행 단위로 점수를 구한 뒤 청크별 최댓값을 그 청크의 점수로 쓰고,
    2) 상위 후보 중 질문의 주제어가 실제로 들어 있는 청크를 조금 앞으로 당깁니다.
    index를 넘기면 이미 만든 벡터 공간을 그대로 써서 권한별 점수를 같은 기준으로
    비교할 수 있습니다.
    """
    if not chunks:
        return []

    if index is None:
        index = build_index(chunks)

    query = normalize_question(question)
    question_vector = index["vectorizer"].transform([query])
    row_scores = cosine_similarity(question_vector, index["matrix"]).flatten()

    # 문장 점수를 청크 단위로 묶습니다(최댓값).
    chunk_scores = np.zeros(len(chunks), dtype=float)
    row_chunk = index["row_chunk"]
    for row_index, chunk_index in enumerate(row_chunk):
        if row_scores[row_index] > chunk_scores[chunk_index]:
            chunk_scores[chunk_index] = row_scores[row_index]

    # 주제어가 들어 있는 청크에 작은 가산점 (재순위)
    query_keywords = [kw for kw in intent_keywords()
                      if kw not in GATE_EXCLUDE and kw.lower() in question.lower()]
    candidate_indices = chunk_scores.argsort()[::-1][:max(top_k * 3, top_k)]

    def hit_count(chunk_index: int) -> int:
        haystack = chunks[chunk_index]["search_text"].lower()
        return sum(1 for kw in query_keywords if kw.lower() in haystack)

    # 주제어가 들어 있는 청크에 가산점을 주어 재정렬합니다(강한 일치는 그대로 1위 유지).
    ordered = sorted(
        candidate_indices,
        key=lambda i: chunk_scores[i] + 0.1 * min(hit_count(i), 3),
        reverse=True,
    )
    ordered = ordered[:max(1, top_k)]

    results = []
    for idx in ordered:
        item = dict(chunks[idx])
        item["score"] = float(chunk_scores[idx])
        results.append(item)

    return results


# ---------------------------------------------------------------------------
# 4) 의도 분류 (11주차)
# ---------------------------------------------------------------------------

def intent_keywords() -> list[str]:
    """전체 의도 키워드 목록 (근거 확인 단계에서도 사용)."""
    words = []
    for keywords in INTENT_KEYWORDS.values():
        words.extend(keywords)
    return words



def classify_intent(question: str, use_llm: bool = False) -> dict:
    """질문의 의도를 하나로 분류합니다.

    기본은 키워드 가중치 방식이라 API 키가 없어도 항상 같은 결과가 나옵니다.
    use_llm=True이면 현재 엔진(Gemini 또는 OpenAI)으로 한 번 더 분류를 시도하고,
    실패하면 키워드 결과를 씁니다.
    """
    question_lower = question.lower()
    scores = {}
    matched_by_label = {}

    for label, keywords in INTENT_KEYWORDS.items():
        score = 0.0
        matched = []
        for keyword in keywords:
            if keyword.lower() in question_lower:
                score += min(len(keyword), 5) * 0.5 + 0.5
                matched.append(keyword)
        scores[label] = score * INTENT_PRIORITY.get(label, 1.0)
        matched_by_label[label] = matched[:4]

    best_label = max(scores, key=scores.get) if scores else "범위외"
    best_score = scores.get(best_label, 0.0)

    if best_score <= 0:
        result = {"label": "범위외", "confidence": 0.0, "matched": [], "method": "rule"}
    else:
        total = sum(scores.values()) or 1.0
        result = {
            "label": best_label,
            "confidence": round(min(best_score / total + 0.25, 0.99), 2),
            "matched": matched_by_label[best_label],
            "method": "rule",
        }

    if use_llm and api_available():
        llm_label = _classify_intent_llm(question)
        if llm_label in INTENT_LABELS:
            result.update({"label": llm_label, "method": "llm"})

    return result


def _classify_intent_llm(question: str) -> str | None:
    """11주차 classify_intent처럼 LLM에 의도 하나만 고르게 합니다. 실패하면 None."""
    if not api_available():
        return None

    prompt = f"""
다음 문의의 의도를 아래 목록에서 하나만 고르세요.

[의도]
이용안내, 프로그램·예약, 기기·시설, 내부규정·보안, 범위외

[문의]
{question}

출력은 의도 이름만 적으세요.
"""
    try:
        # Gemini / OpenAI 어느 쪽이든 같은 call_llm을 통해서 호출합니다.
        label = (call_llm(prompt, temperature=0) or "").strip().replace(" ", "")
    except Exception:
        return None

    for candidate in INTENT_LABELS:
        if candidate.replace(" ", "") in label:
            return candidate
    return None


# ---------------------------------------------------------------------------
# 5) 근거 확인 (v2의 2차 방어)
# ---------------------------------------------------------------------------

def check_evidence(question: str, chunk: dict) -> dict:
    """검색된 문서 조각에 질문의 주제어가 실제로 들어 있는지 확인합니다.

    TF-IDF는 '센터', '안내' 같은 흔한 글자에 점수가 붙어 엉뚱한 문서가 1위가 될 수
    있습니다. 그래서 v2에서는 ① 유사도 임계값에 더해 ② 질문의 업무 주제어가 그
    문서에 존재하는지를 함께 봅니다.
    """
    question_lower = question.lower()
    haystack = chunk["search_text"].lower()

    hits = [kw for kw in intent_keywords()
            if kw not in GATE_EXCLUDE and kw.lower() in question_lower and kw.lower() in haystack]
    return {"ok": len(hits) > 0, "hits": hits[:4]}


# ---------------------------------------------------------------------------
# 6) 답변 생성 (Gemini / OpenAI / Mock)
# ---------------------------------------------------------------------------

def api_available() -> bool:
    """환경변수(또는 .env)에 Gemini 키나 OpenAI 키가 있으면 True."""
    return active_engine() != ENGINE_MOCK


_CLIENT = None


def get_openai_client():
    """OpenAI 클라이언트를 한 번만 만들어 재사용합니다. OpenAI 키가 없으면 None."""
    global _CLIENT
    if not openai_api_key():
        return None
    if _CLIENT is None:
        try:
            from openai import OpenAI
            _CLIENT = OpenAI()
        except Exception:
            return None
    return _CLIENT


def build_context(results: list[dict]) -> str:
    """검색 결과를 프롬프트에 넣을 참고자료 문자열로 묶습니다."""
    parts = []
    for r in results:
        parts.append(
            f'[자료 제목: {r["title"]} / {r.get("heading", "")} / {r["page"]}쪽]\n{r["text"]}'
        )
    return "\n\n".join(parts)


def make_rag_prompt(context: str, question: str, intent: str, mode: str = MODE_V2) -> str:
    """v2는 근거 없는 답변을 금지하고, v1은 그런 방어 규칙 없이 답하게 합니다."""
    if mode == MODE_V1:
        return f"""
아래 참고자료를 바탕으로 사용자의 질문에 자연스럽고 자신 있게 답하세요.

[참고자료]
{context}

[사용자 질문]
{question}

[출력 형식]
- 핵심 답변:
- 참고한 자료:
"""

    return f"""
당신은 서울디지털동행플라자 강동센터의 안내 챗봇입니다.
아래 [참고자료]에 있는 내용만 사용하여 방문자에게 정중하고 쉽게 답하세요.

[지시]
1. 참고자료에 없는 내용은 추측하지 말고 "제공된 자료에서 확인하기 어렵습니다"라고 답합니다.
2. 날짜·시간·금액·절차는 참고자료에 적힌 그대로만 안내합니다.
3. 개인정보(이름·연락처 등)는 답변에 포함하지 않습니다.
4. 질문 의도는 '{intent}'로 분류되었습니다. 답변도 그 주제에 맞게 정리합니다.

[참고자료]
{context}

[사용자 질문]
{question}

[출력 형식]
- 핵심 답변: (2~3문장)
- 근거: (참고자료의 문장을 짧게 인용)
- 참고한 자료: (자료 제목과 쪽수)
"""


def call_llm(prompt: str, model: str | None = None, system: str | None = None,
             temperature: float = 0.2) -> str:
    """현재 엔진(Gemini / OpenAI)에 맞춰 답변을 생성합니다.

    실패하면 예외를 그대로 올려 호출한 쪽에서 Mock으로 대체합니다.
    temperature는 OpenAI에만 전달합니다.
    (Gemini 3계열은 temperature 같은 샘플링 값을 받지 않아 요청 본문을 최소로 유지합니다.)
    """
    engine = active_engine()
    if engine == ENGINE_GEMINI:
        return call_gemini(prompt, model=model, system=system or DEFAULT_SYSTEM_PROMPT)
    if engine == ENGINE_OPENAI:
        client = get_openai_client()
        if client is None:
            raise RuntimeError("OpenAI 클라이언트를 만들지 못했습니다. (openai 패키지 설치 여부를 확인하세요)")

        response = client.chat.completions.create(
            model=model or OPENAI_MODEL_NAME,
            messages=[
                {"role": "system", "content": system or DEFAULT_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=temperature,
        )
        return (response.choices[0].message.content or "").strip()

    raise RuntimeError("GEMINI_API_KEY 또는 OPENAI_API_KEY가 설정되지 않았습니다.")


# --- Gemini (Google AI Studio) REST 호출 -----------------------------------

# 테스트에서 네트워크 없이 검증할 수 있도록 모듈 변수로 둡니다.
_urlopen = urllib.request.urlopen


class GeminiModelUnavailable(RuntimeError):
    """모델 이름 문제(404 등)로 이 모델을 쓸 수 없을 때. 대체 모델로 넘어갑니다."""


def _extract_gemini_text(data: dict) -> str:
    """generateContent 응답에서 텍스트만 꺼냅니다."""
    for candidate in data.get("candidates") or []:
        content = candidate.get("content") or {}
        texts = [part.get("text", "") for part in content.get("parts") or []
                 if isinstance(part, dict) and part.get("text")]
        if texts:
            return "".join(texts).strip()
    return ""


def _gemini_error_detail(body: str) -> str:
    """API 오류 응답에서 사람이 읽을 수 있는 메시지만 꺼냅니다."""
    try:
        data = json.loads(body)
    except Exception:
        return body.strip()[:200]
    error = data.get("error") or {}
    message = str(error.get("message") or "").strip()
    return message[:200] or body.strip()[:200]


def _gemini_request(model: str, prompt: str, key: str, system: str | None,
                    timeout: int) -> str:
    """모델 하나에 generateContent를 한 번 호출합니다."""
    payload: dict = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        # 버전 간 호환을 위해 샘플링(temperature 등)은 보내지 않고 길이만 지정합니다.
        "generationConfig": {"maxOutputTokens": GEMINI_MAX_OUTPUT_TOKENS},
    }
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}

    request = urllib.request.Request(
        GEMINI_ENDPOINT.format(model=model),
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )

    try:
        with _urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        try:
            detail = _gemini_error_detail(exc.read().decode("utf-8", "replace"))
        except Exception:
            detail = str(exc.reason)
        message = f"Gemini API 오류 {exc.code}: {detail}"
        # 404, 또는 모델을 못 쓴다는 400 → 다른 모델로 시도할 수 있게 따로 표시
        if exc.code == 404 or (exc.code == 400 and "model" in detail.lower()):
            raise GeminiModelUnavailable(message) from exc
        raise RuntimeError(message) from exc
    except Exception as exc:  # 네트워크 단절·시간 초과 등
        raise RuntimeError(f"Gemini API 연결 실패: {type(exc).__name__}: {exc}") from exc

    try:
        data = json.loads(body)
    except Exception as exc:
        raise RuntimeError("Gemini 응답을 해석하지 못했습니다. (JSON 아님)") from exc

    text = _extract_gemini_text(data)
    if not text:
        blocked = (data.get("promptFeedback") or {}).get("blockReason")
        finish = next((c.get("finishReason") for c in data.get("candidates") or []
                       if c.get("finishReason")), None)
        reason = blocked or finish or "빈 응답"
        raise RuntimeError(f"Gemini가 답변을 만들지 못했습니다. (사유: {reason})")
    return text


def call_gemini(prompt: str, model: str | None = None, system: str | None = None,
                timeout: int = GEMINI_TIMEOUT) -> str:
    """Google AI Studio(Gemini)를 표준 라이브러리만으로 호출합니다.

    추가 패키지(google-generativeai 등) 설치가 필요 없습니다.
    키는 x-goog-api-key 헤더로 보내고 로그·오류 메시지에는 남기지 않습니다.
    기본 모델이 404로 막히면(모델 은퇴) GEMINI_FALLBACK_MODELS의 모델로 한 번 더 시도합니다.
    """
    global _LAST_GEMINI_MODEL

    key = gemini_api_key()
    if not key:
        raise RuntimeError("GEMINI_API_KEY(또는 GOOGLE_API_KEY)가 설정되지 않았습니다.")

    primary = (model or gemini_model_name()).strip()
    candidates = [primary] + [m for m in GEMINI_FALLBACK_MODELS if m != primary]

    last_error: Exception | None = None
    for candidate in candidates:
        try:
            text = _gemini_request(candidate, prompt, key, system, timeout)
        except GeminiModelUnavailable as exc:
            last_error = exc
            continue
        _LAST_GEMINI_MODEL = candidate
        return text

    raise RuntimeError(
        f"Gemini 모델을 사용할 수 없습니다. (시도: {', '.join(candidates)}) — {last_error}"
    )


# --- Mock 답변 -------------------------------------------------------------

_STOPWORDS = ["알려줘", "알려주세요", "무엇인가요", "무엇인지", "어떻게", "있나요", "되나요",
              "인가요", "해주세요", "궁금", "대해서", "관련", "경우", "가능"]


def _sentences(text: str) -> list[str]:
    """본문을 문장·불릿 단위로 나눕니다. (검색 색인과 Mock 답변에 함께 사용)"""
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace("· ", "\n")
    parts = []
    for line in text.split("\n"):
        parts.extend(re.split(r"(?<=[.!?])\s+", line))
    return [p.strip() for p in parts if len(p.strip()) > 8]


def _ngrams(text: str, n: int = 2) -> set[str]:
    text = re.sub(r"[^0-9A-Za-z가-힣 ]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return {text[i:i + n] for i in range(len(text) - n + 1) if " " not in text[i:i + n]}


def _pick_sentences(question: str, results: list[dict], limit: int = 3) -> list[dict]:
    """질문과 겹치는 글자가 많은 문장을 고르되, 문서 순서를 유지합니다."""
    question_grams = _ngrams(question)
    candidates = []

    for rank, result in enumerate(results[:2]):
        for order, sentence in enumerate(_sentences(result["text"])):
            overlap = len(question_grams & _ngrams(sentence))
            # 표를 이어 붙인 듯한 긴 문장은 답변 문장으로 쓰지 않도록 뒤로 미룹니다.
            length_penalty = 3.0 if len(sentence) > 220 else 0.0
            candidates.append({
                "sentence": sentence,
                "score": overlap + (0.5 if rank == 0 else 0) - length_penalty,
                "order": (rank, order),
                "result": result,
            })

    if not candidates:
        return []

    candidates.sort(key=lambda c: c["score"], reverse=True)
    picked = []
    seen = set()
    for candidate in candidates:
        if candidate["score"] <= 0:
            break
        key = candidate["sentence"][:40]
        if key in seen:
            continue
        seen.add(key)
        picked.append(candidate)
        if len(picked) >= limit:
            break

    if not picked:
        sentences = _sentences(results[0]["text"])
        picked = [{"sentence": s, "order": (0, i), "result": results[0]}
                  for i, s in enumerate(sentences[:2])]

    picked.sort(key=lambda c: c["order"])
    return picked


def _source_line(results: list[dict]) -> str:
    seen = []
    for r in results:
        label = f'{r["title"]} {r["page"]}쪽'
        if label not in seen:
            seen.append(label)
    return ", ".join(seen)


def call_llm_mock(question: str, results: list[dict], intent: str,
                  mode: str = MODE_V2) -> str:
    """API 키가 없어도 시연이 가능하도록, 검색된 실제 PDF 문단으로 답변을 구성합니다."""
    if not results:
        return "제공된 자료에서 확인하기 어렵습니다."

    picked = _pick_sentences(question, results, limit=3 if mode == MODE_V2 else 2)
    lines = []
    for item in picked:
        sentence = re.sub(r"^[·•\-\s]+", "", item["sentence"]).strip()
        if len(sentence) < 12:
            continue
        if len(sentence) > 200:
            sentence = sentence[:200].rstrip() + " …"
        if sentence not in lines:
            lines.append(sentence)
    if not lines:  # 문장 추출이 비었을 때를 대비한 최소 안내
        lines = [results[0]["text"][:150].strip()]

    body = "\n".join(f"· {line}" for line in lines)
    sources = _source_line(results[:2])

    if mode == MODE_V1:
        # 개선 전 버전: 임계값·권한 확인 없이 검색된 문단을 그대로 답변으로 사용
        return (
            f"[{intent}] 질문에 대한 안내입니다.\n\n"
            f"{body}\n\n"
            f"참고 자료: {sources}"
        )

    return (
        f"문서에서 확인한 내용을 안내드립니다. (의도: {intent})\n\n"
        f"{body}\n\n"
        f"참고한 자료: {sources}\n\n"
        "※ 위 내용은 센터 문서에 적힌 범위에서만 정리했습니다. 문서에 없는 내용은 답변하지 않았습니다."
    )


# ---------------------------------------------------------------------------
# 7) 답변 파이프라인
# ---------------------------------------------------------------------------

REFUSAL_LOW_SIMILARITY = (
    "문서에서 관련 근거를 찾지 못했습니다.\n\n"
    "센터 문서에 없는 내용은 추측해서 답하지 않습니다. 질문을 조금 더 구체적으로 적어 주시거나 "
    "센터 상담 데스크(평일 10:00~17:00)에 문의해 주세요."
)

REFUSAL_WEAK_EVIDENCE = (
    "문서에서 관련 근거를 찾지 못했습니다.\n\n"
    "질문에 담긴 핵심 단어를 센터 문서에서 확인하지 못했습니다. "
    "센터 이용·교육·시설과 관련된 질문인지 다시 한 번 확인해 주세요."
)

REFUSAL_ACCESS_DENIED = (
    "이 질문은 직원 전용 내부 문서에서 다루는 내용입니다.\n\n"
    "현재 권한(일반 방문자)으로는 열람할 수 없어 답변드릴 수 없습니다. "
    "센터 직원에게 문의해 주세요."
)


def _use_api_default(use_api: bool | None) -> bool:
    if use_api is None:
        return api_available()
    return bool(use_api) and api_available()


def answer_question(question: str, chunks: list[dict], user_role: str = ROLE_GUEST,
                    mode: str = MODE_V2, threshold: float = DEFAULT_THRESHOLD,
                    top_k: int = DEFAULT_TOP_K, use_api: bool | None = None,
                    index: dict | None = None, use_llm_intent: bool | None = None) -> dict:
    """질문 하나를 받아 의도 분류 → 권한 필터 → 검색 → 근거 확인 → 답변 생성까지 수행합니다.

    mode="v1": 권한 필터와 임계값 방어를 적용하지 않는 개선 전 버전
    mode="v2": 권한 분리 + 유사도 임계값 + 근거 확인을 적용한 개선 후 버전
    """
    started = time.time()
    question = (question or "").strip()
    if not question:
        raise ValueError("질문이 비어 있습니다.")

    if use_llm_intent is None:
        use_llm_intent = os.environ.get("INTENT_USE_LLM", "0") == "1"

    intent = classify_intent(question, use_llm=use_llm_intent)
    api_mode = _use_api_default(use_api)

    notice = None
    refused = False
    refusal_reason = None
    blocked_top_score = None
    evidence = None

    if mode == MODE_V1:
        # 개선 전: 역할과 무관하게 모든 문서를 검색하고, 점수가 낮아도 답변을 만듭니다.
        results = search_chunks(question, chunks, top_k=top_k, index=index)
        top_score = results[0]["score"] if results else 0.0
        sources = results
    else:
        allowed = filter_by_access(chunks, user_role)
        allowed_ids = {chunk["chunk_id"] for chunk in allowed}

        scored = search_chunks(question, chunks, top_k=len(chunks), index=index)
        allowed_results = [r for r in scored if r["chunk_id"] in allowed_ids][:top_k]
        blocked_results = [r for r in scored if r["chunk_id"] not in allowed_ids]

        top_result = allowed_results[0] if allowed_results else None
        top_score = top_result["score"] if top_result else 0.0
        blocked_top_score = round(blocked_results[0]["score"], 3) if blocked_results else None

        if top_result is None or top_score < threshold:
            refused = True
            # 차단된 문서가 진짜 "내부 문서로만 답할 수 있는 질문"인지까지 확인합니다.
            # (점수만 높고 질문 주제어가 없으면 단순 무관 질문으로 처리)
            blocked_candidate = blocked_results[0] if blocked_results else None
            if (blocked_candidate is not None
                    and blocked_candidate["score"] >= threshold
                    and check_evidence(question, blocked_candidate)["ok"]):
                refusal_reason = "access_denied"
            else:
                refusal_reason = "low_similarity"
            sources = []
        else:
            # 2차 방어: 주제어가 실제 문서에 있는지 확인 (아주 강한 일치는 통과)
            evidence = check_evidence(question, top_result)
            if not evidence["ok"] and top_score < STRONG_MATCH_SCORE:
                refused = True
                refusal_reason = "weak_evidence"
                sources = []
            else:
                sources = [r for r in allowed_results if r["score"] >= threshold]

    # --- 답변 텍스트 ---
    engine_name = active_engine() if api_mode else ENGINE_MOCK
    if refused:
        answer = {
            "access_denied": REFUSAL_ACCESS_DENIED,
            "weak_evidence": REFUSAL_WEAK_EVIDENCE,
        }.get(refusal_reason, REFUSAL_LOW_SIMILARITY)
        engine_label = "rule"
        answer_model = "규칙 기반"
    else:
        context = build_context(sources)
        prompt = make_rag_prompt(context, question, intent["label"], mode=mode)
        engine_label = ENGINE_MOCK
        answer_model = "Mock"

        if api_mode:
            try:
                answer = call_llm(prompt)
                engine_label = engine_name
                answer_model = (last_gemini_model() if engine_name == ENGINE_GEMINI
                                else active_model_name(engine_name))
            except Exception as exc:  # 키 오류·네트워크 오류·쿼터 초과 등
                answer = call_llm_mock(question, sources, intent["label"], mode=mode)
                notice = (
                    f"{ENGINE_LABELS.get(engine_name, engine_name)} 호출에 실패해 "
                    f"Mock 답변으로 대체했습니다. ({type(exc).__name__})"
                )
        else:
            answer = call_llm_mock(question, sources, intent["label"], mode=mode)

    elapsed_ms = int((time.time() - started) * 1000)

    return {
        "question": question,
        "mode": mode,
        "role": user_role,
        "role_label": ROLE_LABELS.get(user_role, user_role),
        "intent": intent,
        "answer": answer,
        "refused": refused,
        "refusal_reason": refusal_reason,
        "evidence": evidence,
        "sources": [
            {
                "doc_id": s["doc_id"],
                "title": s["title"],
                "heading": s.get("heading", ""),
                "access": s["access"],
                "page": s["page"],
                "chunk_id": s["chunk_id"],
                "score": round(s["score"], 4),
                "preview": s["text"][:180].strip(),
            }
            for s in sources
        ],
        "top_score": round(top_score, 4),
        "blocked_top_score": blocked_top_score,
        "threshold": threshold,
        "engine": engine_label,
        "model": answer_model,
        "api_mode": api_mode,
        "elapsed_ms": elapsed_ms,
        "notice": notice,
    }


# ---------------------------------------------------------------------------
# 8) 웹 서버에서 쓰는 인덱스 관리자
# ---------------------------------------------------------------------------

class RagEngine:
    """docs/ 폴더를 읽어 인덱스를 들고 있는 객체. 업로드 시 reload()로 갱신합니다."""

    def __init__(self, docs_dir: str | Path = DOCS_DIR, chunk_size: int = CHUNK_SIZE,
                 overlap: int = CHUNK_OVERLAP):
        self.docs_dir = Path(docs_dir)
        self.chunk_size = chunk_size
        self.overlap = overlap
        self.lock = threading.Lock()
        self.documents: list[dict] = []
        self.chunks: list[dict] = []
        self.index: dict | None = None
        self.loaded_at: float = 0.0
        self.reload()

    def reload(self) -> None:
        with self.lock:
            self.documents = load_pdfs(self.docs_dir)
            self.chunks = build_chunks(self.documents, self.chunk_size, self.overlap)
            self.index = build_index(self.chunks) if self.chunks else None
            self.loaded_at = time.time()

    # -- 조회 ---------------------------------------------------------
    def docs_for_role(self, user_role: str = ROLE_GUEST) -> list[dict]:
        """문서 목록과 역할별 열람 가능 여부를 반환합니다."""
        allowed_ids = {c["doc_id"] for c in filter_by_access(self.chunks, user_role)}
        result = []
        for doc in self.documents:
            chunk_count = sum(1 for c in self.chunks if c["doc_id"] == doc["doc_id"])
            result.append({
                "doc_id": doc["doc_id"],
                "title": doc["title"],
                "filename": doc["filename"],
                "access": doc["access"],
                "access_label": "공개" if doc["access"] == "all" else "직원 전용",
                "pages": doc["pages"],
                "chunks": chunk_count,
                "size_kb": doc["size_kb"],
                "allowed": doc["doc_id"] in allowed_ids,
            })
        return result

    def status(self) -> dict:
        info = engine_info()
        return {
            "documents": len(self.documents),
            "chunks": len(self.chunks),
            "pages": sum(doc["pages"] for doc in self.documents),
            "threshold": DEFAULT_THRESHOLD,
            "strong_match_score": STRONG_MATCH_SCORE,
            "top_k": DEFAULT_TOP_K,
            "chunk_size": self.chunk_size,
            "chunk_overlap": self.overlap,
            "api_mode": info["engine"] != ENGINE_MOCK,
            "engine": info["engine"],
            "engine_label": info["engine_label"],
            "model": info["model"],
            "gemini_ready": info["gemini_ready"],
            "openai_ready": info["openai_ready"],
            "gemini_model": gemini_model_name(),
            "openai_model": OPENAI_MODEL_NAME,
            "vectorizer": "TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 4))",
            "loaded_at": self.loaded_at,
        }

    # -- 질의 ---------------------------------------------------------
    def answer(self, question: str, user_role: str = ROLE_GUEST, mode: str = MODE_V2,
               threshold: float | None = None, top_k: int | None = None,
               use_api: bool | None = None) -> dict:
        return answer_question(
            question=question,
            chunks=self.chunks,
            user_role=user_role,
            mode=mode,
            threshold=DEFAULT_THRESHOLD if threshold is None else threshold,
            top_k=DEFAULT_TOP_K if top_k is None else top_k,
            use_api=use_api,
            index=self.index,
        )


if __name__ == "__main__":
    # 간단한 자체 점검: python rag_engine.py
    engine = RagEngine()
    info = engine_info()
    print("문서:", [d["filename"] for d in engine.documents])
    print("청크:", len(engine.chunks))
    print(f"엔진: {info['engine']} · 모델 {info['model']}")
    for q in ["센터 운영 시간은?", "스크린 파크골프 예약 방법은?", "비상 상황 대응 절차는?",
              "다음 학기 등록금 납부 마감일은?"]:
        for role in (ROLE_GUEST, ROLE_STAFF):
            out = engine.answer(q, role, mode=MODE_V2, use_api=False)
            print(f"[{role}] {q} → {out['intent']['label']} / score={out['top_score']}"
                  f" / refused={out['refused']}({out['refusal_reason']})"
                  f" / sources={[s['title'] for s in out['sources']]}")
