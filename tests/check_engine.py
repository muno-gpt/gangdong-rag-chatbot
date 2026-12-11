"""
RAG 엔진 · Flask API 자동 점검
================================

  python tests/check_engine.py

기말 과제 검증 항목을 그대로 확인합니다.
  0) 엔진 선택 (GEMINI_API_KEY → Gemini, OPENAI_API_KEY → OpenAI, 없으면 Mock) · .env 파서
  1) PDF 3종 로드 · 한글 텍스트 추출 · macOS NFD 파일명(자모 분리) 접근 등급·제목
  2) split_text 청킹(겹침 포함)
  3) filter_by_access 역할별 문서 수
  4) v1/v2 × guest/staff 권한 차단
  5) 임계값 미달 질문 거절
  6) 문서에 없는 질문 거절
  7) 의도 분류 5종
  8) Gemini REST 호출 형식 · 응답 파싱 · 실패 시 Mock 폴백 (가짜 응답으로 네트워크 없이 검증)
  9) Flask API 응답 (/api/status, /api/docs, /api/chat, /api/compare, /api/upload)
 10) 질문 배터리 (정상 질문 거절 0 · 무관 질문 오답 0)

하나라도 실패하면 종료 코드 1을 돌려줍니다.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unicodedata
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import rag_engine as R  # noqa: E402

PASS, FAIL = "PASS", "FAIL"
results: list[tuple[str, str, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((PASS if ok else FAIL, name, detail))
    print(f"[{PASS if ok else FAIL}] {name}" + (f" — {detail}" if detail else ""))
    return ok


# ---------------------------------------------------------------------------
# 0) 엔진 선택 · .env 파서 (네트워크 없이)
# ---------------------------------------------------------------------------
KEY_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY")


@contextlib.contextmanager
def env(**values):
    """테스트 동안만 환경변수를 바꾸고 원래대로 되돌립니다."""
    saved = {k: os.environ.get(k) for k in values}
    try:
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def engine_with(gemini=None, google=None, openai=None) -> str:
    with env(GEMINI_API_KEY=gemini, GOOGLE_API_KEY=google, OPENAI_API_KEY=openai):
        return R.active_engine()


check("엔진 선택 · GEMINI_API_KEY → gemini", engine_with(gemini="AIza-test") == "gemini",
      f"model={R.active_model_name('gemini')}")
check("엔진 선택 · GOOGLE_API_KEY 별칭 → gemini", engine_with(google="AIza-test") == "gemini")
check("엔진 선택 · Gemini 키가 있으면 OpenAI 키보다 우선",
      engine_with(gemini="AIza-test", openai="sk-test") == "gemini")
check("엔진 선택 · OPENAI_API_KEY만 있으면 openai", engine_with(openai="sk-test") == "openai",
      f"model={R.active_model_name('openai')}")
check("엔진 선택 · 키가 없으면 mock", engine_with() == "mock")

with tempfile.TemporaryDirectory() as tmp:
    dotenv = Path(tmp) / ".env"
    dotenv.write_text(
        "# 주석 줄\n"
        "GEMINI_API_KEY=\"AIza-quoted\"\n"
        "export OPENAI_API_KEY=sk-export  # 뒤 주석\n"
        "INTENT_USE_LLM=0\n"
        "\n"
        "WEIRD LINE\n",
        encoding="utf-8",
    )
    parsed = R.parse_env_file(dotenv)
    check(".env 파서 (따옴표·export·주석)",
          parsed.get("GEMINI_API_KEY") == "AIza-quoted"
          and parsed.get("OPENAI_API_KEY") == "sk-export"
          and "WEIRD LINE" not in parsed,
          str(parsed))
    check(".env 파서 (없는 파일)", R.parse_env_file(Path(tmp) / "nope.env") == {})

with tempfile.TemporaryDirectory() as tmp:
    dotenv = Path(tmp) / ".env"
    dotenv.write_text("GEMINI_API_KEY=AIza-from-file\n", encoding="utf-8")
    with env(GEMINI_API_KEY="AIza-from-shell"):
        loaded = R.load_env_file(dotenv)
        check(".env 로드 시 기존 환경변수 우선",
              loaded == {} and os.environ["GEMINI_API_KEY"] == "AIza-from-shell", str(loaded))
    with env(GEMINI_API_KEY=None):
        loaded = R.load_env_file(dotenv)
        check(".env 로드 (변수 비어 있을 때)",
              os.environ.get("GEMINI_API_KEY") == "AIza-from-file", str(loaded))

# ---------------------------------------------------------------------------
# 1) 문서 로드
# ---------------------------------------------------------------------------
engine = R.RagEngine()

check("PDF 3종 로드", len(engine.documents) == 3,
      f"{len(engine.documents)}건: {[d['filename'] for d in engine.documents]}")

check("청크 생성", len(engine.chunks) > 20, f"{len(engine.chunks)}개 청크")

korean_ok = all(
    any("\uac00" <= ch <= "\ud7a3" for ch in doc["text"])
    for doc in engine.documents
)
check("한글 텍스트 추출(깨짐 없음)", korean_ok, f"총 {sum(d['pages'] for d in engine.documents)}쪽")

access_map = {doc["doc_id"]: doc["access"] for doc in engine.documents}
check("파일 이름 기반 접근 등급", access_map.get("doc01") == "all"
      and access_map.get("doc02") == "all" and access_map.get("doc03") == "staff",
      str(access_map))

# ---------------------------------------------------------------------------
# 1-1) macOS NFD 파일명 (자모 분리) 대응
# ---------------------------------------------------------------------------
# APFS/HFS+에서는 '공개'가 '공개'처럼 자모로 풀려 저장됩니다.
# 정규화 없이 비교하면 공개 문서가 전부 staff로 잘못 분류됩니다.
NFD_CASES = [
    ("01_센터_이용안내_공개.pdf", "all"),
    ("02_교육프로그램_FAQ_공개.pdf", "all"),
    ("03_직원용_내부운영지침_비공개.pdf", "staff"),
    ("04_직원용_내부운영지침.pdf", "staff"),      # 표시가 없으면 안전하게 직원 전용
    ("05_public_guide.pdf", "all"),
    ("06_internal_memo.pdf", "staff"),
]

nfd_results = {name: R.access_from_filename(unicodedata.normalize("NFD", name))
               for name, _ in NFD_CASES}
check("NFD 파일명 접근 등급 (macOS)",
      all(nfd_results[name] == want for name, want in NFD_CASES),
      str(nfd_results))

nfc_results = {name: R.access_from_filename(name) for name, _ in NFD_CASES}
check("NFC 파일명 접근 등급 (기존 동작 유지)",
      all(nfc_results[name] == want for name, want in NFD_CASES),
      str(nfc_results))

mixed_name = "01_" + unicodedata.normalize("NFD", "센터_이용안내") + "_공개"
check("NFC·NFD 혼합 파일명도 판별", R.access_from_filename(mixed_name) == "all",
      R.access_from_filename(mixed_name))

nfd_titles = {name: R._title_from_filename(Path(unicodedata.normalize("NFD", name)))
              for name, _ in NFD_CASES[:3]}
check("NFD 파일명 제목 추출 ('공개' 제거 · NFC 출력)",
      nfd_titles["01_센터_이용안내_공개.pdf"] == "센터 이용안내"
      and nfd_titles["02_교육프로그램_FAQ_공개.pdf"] == "교육프로그램 FAQ"
      and nfd_titles["03_직원용_내부운영지침_비공개.pdf"] == "직원용 내부운영지침"
      and all(unicodedata.is_normalized("NFC", title) for title in nfd_titles.values()),
      str(nfd_titles))

# NFD 이름 그대로 폴더에 넣고 load_pdfs 전체 흐름을 확인합니다.
with tempfile.TemporaryDirectory() as tmp:
    tmp_dir = Path(tmp)
    for name in ("01_센터_이용안내_공개.pdf", "02_교육프로그램_FAQ_공개.pdf",
                 "03_직원용_내부운영지침_비공개.pdf"):
        (tmp_dir / unicodedata.normalize("NFD", name)).write_bytes((ROOT / "docs" / name).read_bytes())
    nfd_docs = R.load_pdfs(tmp_dir)
    nfd_map = {doc["doc_id"]: doc["access"] for doc in nfd_docs}
    nfd_texts = "".join(doc["text"] for doc in nfd_docs)
    nfd_engine = R.RagEngine(tmp_dir)
    nfd_guest = nfd_engine.docs_for_role(R.ROLE_GUEST)
    nfd_staff = nfd_engine.docs_for_role(R.ROLE_STAFF)

check("NFD 이름 PDF 폴더 로드 · 등급·제목·파일명",
      nfd_map == {"doc01": "all", "doc02": "all", "doc03": "staff"}
      and all(unicodedata.is_normalized("NFC", doc["title"]) for doc in nfd_docs)
      and all(unicodedata.is_normalized("NFC", doc["filename"]) for doc in nfd_docs)
      and len(nfd_texts) > 100,
      str([(doc["doc_id"], doc["access"], doc["title"]) for doc in nfd_docs]))

check("NFD 이름 폴더에서도 방문자는 공개 2건만",
      sum(1 for doc in nfd_guest if doc["allowed"]) == 2
      and {doc["doc_id"] for doc in nfd_guest if doc["allowed"]} == {"doc01", "doc02"}
      and sum(1 for doc in nfd_staff if doc["allowed"]) == 3,
      f"방문자 {sum(1 for d in nfd_guest if d['allowed'])}건 / 직원 {sum(1 for d in nfd_staff if d['allowed'])}건")

# ---------------------------------------------------------------------------
# 2) split_text
# ---------------------------------------------------------------------------
text = "가나다라마바사아자차카타파하" * 20
pieces = R.split_text(text, chunk_size=50, overlap=10)
joined_ok = all(pieces[i][-10:] == pieces[i + 1][:10] for i in range(len(pieces) - 1))
check("split_text 청킹·겹침", len(pieces) > 1 and joined_ok,
      f"{len(pieces)}조각, 첫 조각 {len(pieces[0])}자")

tiny = R.split_text("짧은글", chunk_size=100, overlap=10)
check("split_text 짧은 입력", tiny == ["짧은글"], str(tiny))

safe = R.split_text("가" * 40, chunk_size=10, overlap=99)  # 겹침이 더 큰 잘못된 설정
check("split_text 겹침 방어", len(safe) > 0 and all(len(x) <= 10 for x in safe), f"{len(safe)}조각")

# ---------------------------------------------------------------------------
# 3) 권한 필터
# ---------------------------------------------------------------------------
guest_docs = {c["doc_id"] for c in R.filter_by_access(engine.chunks, R.ROLE_GUEST)}
staff_docs = {c["doc_id"] for c in R.filter_by_access(engine.chunks, R.ROLE_STAFF)}
check("filter_by_access(방문자)", guest_docs == {"doc01", "doc02"}, str(sorted(guest_docs)))
check("filter_by_access(직원)", staff_docs == {"doc01", "doc02", "doc03"}, str(sorted(staff_docs)))

# ---------------------------------------------------------------------------
# 4~6) v1 / v2 · 권한 · 임계값
# ---------------------------------------------------------------------------
INTERNAL_Q = "비상 상황 대응 절차는?"
OFFTOPIC_Q = "다음 학기 등록금 납부 마감일은 언제인가요?"

v1_guest = engine.answer(INTERNAL_Q, R.ROLE_GUEST, mode=R.MODE_V1, use_api=False)
check("v1 · 방문자가 내부 문서 열람(개선 전 문제 재현)",
      (not v1_guest["refused"]) and any(s["doc_id"] == "doc03" for s in v1_guest["sources"]),
      f"refused={v1_guest['refused']}, 출처={[s['title'] for s in v1_guest['sources']]}")

v2_guest = engine.answer(INTERNAL_Q, R.ROLE_GUEST, mode=R.MODE_V2, use_api=False)
check("v2 · 방문자 권한 차단",
      v2_guest["refused"] and v2_guest["refusal_reason"] == "access_denied"
      and all(s["doc_id"] != "doc03" for s in v2_guest["sources"]),
      f"reason={v2_guest['refusal_reason']}, blocked={v2_guest['blocked_top_score']}")

v2_staff = engine.answer(INTERNAL_Q, R.ROLE_STAFF, mode=R.MODE_V2, use_api=False)
check("v2 · 직원은 내부 문서로 답변",
      (not v2_staff["refused"]) and any(s["doc_id"] == "doc03" for s in v2_staff["sources"])
      and len(v2_staff["answer"]) > 30,
      f"유사도={v2_staff['top_score']}, 출처={[s['title'] for s in v2_staff['sources']][:2]}")

v1_off = engine.answer(OFFTOPIC_Q, R.ROLE_GUEST, mode=R.MODE_V1, use_api=False)
check("v1 · 문서에 없는 질문에 억지 답변(개선 전 문제 재현)",
      not v1_off["refused"] and len(v1_off["answer"]) > 10,
      f"유사도={v1_off['top_score']}")

v2_off = engine.answer(OFFTOPIC_Q, R.ROLE_GUEST, mode=R.MODE_V2, use_api=False)
check("v2 · 문서에 없는 질문 거절",
      v2_off["refused"] and v2_off["refusal_reason"] in {"low_similarity", "weak_evidence"},
      f"reason={v2_off['refusal_reason']}, 유사도={v2_off['top_score']}, 임계값={v2_off['threshold']}")

check("v2 거절 시 근거 미노출", v2_off["sources"] == [], f"{len(v2_off['sources'])}건")

# ---------------------------------------------------------------------------
# 7) 의도 분류
# ---------------------------------------------------------------------------
intent_cases = [
    ("센터 운영 시간과 위치를 알려줘", "이용안내"),
    ("수강 신청은 어떻게 하나요?", "프로그램·예약"),
    ("키오스크 체험은 어떤 게 있나요?", "기기·시설"),
    ("CCTV 영상 열람 규칙은?", "내부규정·보안"),
    ("오늘 점심 메뉴 추천해줘", "범위외"),
]
intent_ok = all(R.classify_intent(q)["label"] == want for q, want in intent_cases)
check("의도 분류 5종", intent_ok,
      str({q: R.classify_intent(q)["label"] for q, _ in intent_cases}))

# ---------------------------------------------------------------------------
# 8) Gemini REST 호출 · 폴백 (네트워크 없이 검증)
# ---------------------------------------------------------------------------
class FakeResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def gemini_stub(text: str = "가짜 Gemini 답변", capture: dict | None = None,
                status: int | None = None, error: str = "오류"):
    """urlopen을 대신할 가짜 함수. 실제 네트워크를 타지 않습니다."""
    def fake_urlopen(request, timeout=None):
        if capture is not None:
            capture["url"] = request.full_url
            capture["headers"] = {k.lower(): v for k, v in request.headers.items()}
            capture["body"] = json.loads(request.data.decode("utf-8"))
            capture["timeout"] = timeout
        if status is not None:
            raise urllib.error.HTTPError(
                request.full_url, status, error, {},
                io.BytesIO(json.dumps({"error": {"code": status, "message": error}}).encode("utf-8")),
            )
        return FakeResponse({"candidates": [{"content": {"parts": [{"text": text}]},
                                              "finishReason": "STOP"}]})
    return fake_urlopen


PARKGOLF_Q = "스크린 파크골프는 어떻게 예약해?"
original_urlopen = R._urlopen
capture: dict = {}
try:
    R._urlopen = gemini_stub("파크골프는 1층 체험존에서 예약합니다.", capture)
    with env(GEMINI_API_KEY="AIza-test", GOOGLE_API_KEY=None, OPENAI_API_KEY=None, GEMINI_MODEL=None):
        gemini_text = R.call_gemini("테스트 프롬프트", system="시스템 지시")

    check("Gemini endpoint · 모델",
          capture.get("url") == "https://generativelanguage.googleapis.com/v1beta/models/"
                               "gemini-2.5-flash:generateContent",
          str(capture.get("url")))
    body = capture.get("body") or {}
    gen = body.get("generationConfig") or {}
    check("Gemini 요청 본문 (프롬프트·시스템 지시·응답 길이)",
          body.get("contents", [{}])[0].get("parts", [{}])[0].get("text") == "테스트 프롬프트"
          and body.get("systemInstruction", {}).get("parts", [{}])[0].get("text") == "시스템 지시"
          and gen.get("maxOutputTokens", 0) >= 1024
          and not {"temperature", "topP", "topK"} & set(gen),
          json.dumps(gen, ensure_ascii=False))
    check("Gemini 키는 x-goog-api-key 헤더로 (URL에 노출 안 됨)",
          (capture.get("headers") or {}).get("x-goog-api-key") == "AIza-test"
          and "key=" not in str(capture.get("url")),
          str(capture.get("headers", {}).get("x-goog-api-key")))
    check("Gemini 응답 파싱", gemini_text == "파크골프는 1층 체험존에서 예약합니다.", gemini_text)

    # 모델이 은퇴해 404가 나면 대체 모델로 넘어가는지 (gemini-2.5-flash → gemini-3.5-flash-lite)
    calls: list[str] = []

    def fallback_urlopen(request, timeout=None):
        calls.append(request.full_url)
        if "gemini-2.5-flash" in request.full_url:
            raise urllib.error.HTTPError(
                request.full_url, 404, "NOT_FOUND", {},
                io.BytesIO(json.dumps({"error": {"code": 404, "message":
                    "models/gemini-2.5-flash is not found for API version v1beta"}}).encode("utf-8")),
            )
        return FakeResponse({"candidates": [{"content": {"parts": [{"text": "대체 모델 답변"}]}}]})

    R._urlopen = fallback_urlopen
    R._LAST_GEMINI_MODEL = None
    with env(GEMINI_API_KEY="AIza-test", GOOGLE_API_KEY=None, OPENAI_API_KEY=None):
        fallback_text = R.call_gemini("x")
    check("Gemini 모델 404 → 대체 모델 재시도",
          fallback_text == "대체 모델 답변" and len(calls) == 2
          and R.last_gemini_model() == "gemini-3.5-flash-lite",
          f"시도 {len(calls)}회, 마지막 {R.last_gemini_model()}")
    R._LAST_GEMINI_MODEL = None

    # 잘못된 키(400)는 모델 문제가 아니므로 대체 모델로 넘어가지 않아야 함
    bad_key_calls: list[str] = []

    def bad_key_urlopen(request, timeout=None):
        bad_key_calls.append(request.full_url)
        raise urllib.error.HTTPError(
            request.full_url, 400, "INVALID_ARGUMENT", {},
            io.BytesIO(json.dumps({"error": {"code": 400, "message":
                "API key not valid. Please pass a valid API key."}}).encode("utf-8")),
        )

    R._urlopen = bad_key_urlopen
    with env(GEMINI_API_KEY="AIza-test", GOOGLE_API_KEY=None, OPENAI_API_KEY=None):
        try:
            R.call_gemini("x")
            bad_key_error = None
        except RuntimeError as exc:
            bad_key_error = str(exc)
    check("Gemini 잘못된 키 400 → 대체 모델 시도 없이 실패",
          bool(bad_key_error) and "API key not valid" in bad_key_error and len(bad_key_calls) == 1,
          f"시도 {len(bad_key_calls)}회, {bad_key_error}")

    # GEMINI_MODEL 환경변수로 모델을 바꿀 수 있는지
    model_capture: dict = {}
    R._urlopen = gemini_stub("모델 교체 확인", model_capture)
    with env(GEMINI_API_KEY="AIza-test", GEMINI_MODEL="gemini-test-model"):
        R.call_gemini("x")
    check("GEMINI_MODEL 로 모델 지정",
          "models/gemini-test-model:generateContent" in str(model_capture.get("url")),
          str(model_capture.get("url")))
    R._LAST_GEMINI_MODEL = None

    # 답변 생성까지 Gemini로 연결되는지
    R._urlopen = gemini_stub("파크골프는 1층 체험존에서 예약합니다.")
    with env(GEMINI_API_KEY="AIza-test", GOOGLE_API_KEY=None, OPENAI_API_KEY=None, GEMINI_MODEL=None):
        gem_answer = engine.answer(PARKGOLF_Q, R.ROLE_GUEST, mode=R.MODE_V2)
    check("Gemini 모드 답변 · engine/model 표시",
          gem_answer["engine"] == "gemini" and gem_answer["model"] == "gemini-2.5-flash"
          and gem_answer["answer"] == "파크골프는 1층 체험존에서 예약합니다."
          and not gem_answer["notice"],
          f"engine={gem_answer['engine']}, model={gem_answer['model']}, notice={gem_answer['notice']}")

    # 의도 분류도 Gemini를 타는지
    R._urlopen = gemini_stub("프로그램·예약")
    with env(GEMINI_API_KEY="AIza-test", GOOGLE_API_KEY=None, OPENAI_API_KEY=None, GEMINI_MODEL=None):
        llm_intent = R.classify_intent("수강 신청은 어떻게 하나요?", use_llm=True)
    check("Gemini로 의도 분류 (method=llm)",
          llm_intent["method"] == "llm" and llm_intent["label"] == "프로그램·예약", str(llm_intent))

    # HTTP 오류 → RuntimeError(키 미노출) → answer_question은 Mock 폴백
    R._urlopen = gemini_stub(status=429, error="Quota exceeded for quota metric")
    with env(GEMINI_API_KEY="AIza-test", GOOGLE_API_KEY=None, OPENAI_API_KEY=None, GEMINI_MODEL=None):
        try:
            R.call_gemini("x")
            http_error = None
        except RuntimeError as exc:
            http_error = str(exc)
        check("Gemini HTTP 오류 메시지 (코드·사유, 키 미노출)",
              bool(http_error) and "429" in http_error and "AIza-test" not in http_error,
              http_error or "예외 없음")

        fallback = engine.answer(PARKGOLF_Q, R.ROLE_GUEST, mode=R.MODE_V2)
    check("Gemini 호출 실패 → Mock 폴백 + 안내 문구",
          fallback["engine"] == "mock" and bool(fallback["notice"])
          and "Gemini" in (fallback["notice"] or "") and len(fallback["answer"]) > 20,
          fallback["notice"] or "안내 없음")

    # 빈 응답(차단·필터) 안내
    R._urlopen = gemini_stub("")
    with env(GEMINI_API_KEY="AIza-test", GOOGLE_API_KEY=None, OPENAI_API_KEY=None, GEMINI_MODEL=None):
        try:
            R.call_gemini("x")
            empty_error = None
        except RuntimeError as exc:
            empty_error = str(exc)
    check("Gemini 빈 응답 안내", bool(empty_error) and "Gemini" in (empty_error or ""),
          empty_error or "예외 없음")

    # 키가 없을 때의 안내
    with env(GEMINI_API_KEY=None, GOOGLE_API_KEY=None):
        try:
            R.call_gemini("x")
            no_key_error = None
        except RuntimeError as exc:
            no_key_error = str(exc)
    check("Gemini 키 없음 안내", bool(no_key_error) and "GEMINI_API_KEY" in (no_key_error or ""),
          no_key_error or "예외 없음")
finally:
    R._urlopen = original_urlopen

check("urlopen 원상 복구", R._urlopen is original_urlopen)

# ---------------------------------------------------------------------------
# 9) Flask API
# ---------------------------------------------------------------------------
import app as A  # noqa: E402

client = A.app.test_client()

check("GET /", client.get("/").status_code == 200)

status = client.get("/api/status").get_json()
check("/api/status", status["documents"] == 3 and status["chunks"] == len(engine.chunks),
      f"{status['documents']}문서 / {status['chunks']}청크 / 임계값 {status['threshold']}")

with env(GEMINI_API_KEY=None, GOOGLE_API_KEY=None, OPENAI_API_KEY=None):
    mock_status = client.get("/api/status").get_json()
check("/api/status · Mock 엔진 표시",
      mock_status["engine"] == "mock" and mock_status["model"] == "Mock"
      and mock_status["api_mode"] is False and mock_status["gemini_ready"] is False,
      f"engine={mock_status['engine']} / model={mock_status['model']}")

with env(GEMINI_API_KEY="AIza-test", GOOGLE_API_KEY=None, OPENAI_API_KEY=None):
    gemini_status = client.get("/api/status").get_json()
check("/api/status · Gemini 엔진 표시",
      gemini_status["engine"] == "gemini" and gemini_status["model"] == "gemini-2.5-flash"
      and gemini_status["api_mode"] is True and gemini_status["gemini_ready"] is True,
      f"engine={gemini_status['engine']} / model={gemini_status['model']}")

with env(GEMINI_API_KEY=None, GOOGLE_API_KEY=None, OPENAI_API_KEY="sk-test"):
    openai_status = client.get("/api/status").get_json()
check("/api/status · OpenAI 엔진 표시",
      openai_status["engine"] == "openai" and openai_status["model"] == "gpt-4o-mini"
      and openai_status["openai_ready"] is True,
      f"engine={openai_status['engine']} / model={openai_status['model']}")

docs_guest = client.get("/api/docs?role=guest").get_json()
docs_staff = client.get("/api/docs?role=staff").get_json()
check("/api/docs 권한별 목록",
      docs_guest["accessible"] == 2 and docs_staff["accessible"] == 3,
      f"guest {docs_guest['accessible']}건 / staff {docs_staff['accessible']}건")

chat = client.post("/api/chat", json={"question": INTERNAL_Q, "role": "guest", "mode": "v2"})
chat_data = chat.get_json()
check("/api/chat 권한 차단", chat.status_code == 200 and chat_data["refused"] is True,
      f"reason={chat_data.get('refusal_reason')}")

chat2 = client.post("/api/chat", json={"question": "스크린 파크골프는 어떻게 예약해?",
                                       "role": "guest", "mode": "v2"}).get_json()
check("/api/chat 정상 답변", chat2["ok"] and not chat2["refused"] and len(chat2["sources"]) >= 1,
      f"유사도={chat2['top_score']}, 출처={chat2['sources'][0]['title']} {chat2['sources'][0]['page']}쪽")

compare = client.post("/api/compare", json={"question": INTERNAL_Q, "role": "guest"}).get_json()
check("/api/compare", compare["v1"]["refused"] is False and compare["v2"]["refused"] is True,
      f"v1 refused={compare['v1']['refused']} / v2 refused={compare['v2']['refused']}")

check("잘못된 역할 400", client.post("/api/chat", json={"question": "x", "role": "admin"}).status_code == 400)
check("빈 질문 400", client.post("/api/chat", json={"question": "  "}).status_code == 400)
check("500자 초과 400", client.post("/api/chat", json={"question": "가" * 501}).status_code == 400)
check("없는 경로 404", client.get("/api/nope").status_code == 404)

# 업로드: 샘플 PDF를 공개 등급으로 올렸다가 되돌립니다.
sample = ROOT / "docs" / "02_교육프로그램_FAQ_공개.pdf"
uploaded_name = "테스트업로드_공개.pdf"
target = ROOT / "docs" / uploaded_name
before = len(engine.documents)
try:
    with open(sample, "rb") as fp:
        resp = client.post("/api/upload", data={
            "file": (io.BytesIO(fp.read()), "테스트업로드.pdf"),
            "access": "all",
        }, content_type="multipart/form-data")
    data = resp.get_json()
    after = len(A.ENGINE.documents)
    check("/api/upload", resp.status_code == 200 and data["ok"] and after == before + 1,
          f"{data.get('filename')} · 문서 {before}→{after}")
finally:
    for leftover in ROOT.glob("docs/테스트업로드*.pdf"):
        leftover.unlink(missing_ok=True)
    A.ENGINE.reload()

check("업로드 후 원상 복구", len(A.ENGINE.documents) == before, f"{len(A.ENGINE.documents)}건")

# 업로드 파일명이 NFD(macOS 브라우저)로 와도 NFC로 저장되고 등급이 어긋나지 않는지
nfd_upload_name = unicodedata.normalize("NFD", "테스트업로드_비공개.pdf")
check("/api/upload · NFD 파일명 정리(NFC)",
      A._safe_filename(nfd_upload_name) == "테스트업로드_비공개.pdf",
      repr(A._safe_filename(nfd_upload_name)))

before = len(engine.documents)
try:
    with open(sample, "rb") as fp:
        resp = client.post("/api/upload", data={
            "file": (io.BytesIO(fp.read()), nfd_upload_name),
            "access": "staff",
        }, content_type="multipart/form-data")
    data = resp.get_json()
    uploaded = next((doc for doc in A.ENGINE.documents
                     if doc["filename"].startswith("테스트업로드")), None)
    check("/api/upload · NFD 파일명 등급 판별",
          resp.status_code == 200 and data["ok"]
          and uploaded is not None and uploaded["access"] == "staff"
          and len(A.ENGINE.documents) == before + 1,
          f"{data.get('filename')} → {(uploaded or {}).get('access')}")
finally:
    for leftover in ROOT.glob("docs/테스트업로드*.pdf"):
        leftover.unlink(missing_ok=True)
    A.ENGINE.reload()

check("NFD 업로드 후 원상 복구", len(A.ENGINE.documents) == before,
      f"{len(A.ENGINE.documents)}건")

# ---------------------------------------------------------------------------
# 10) 질문 배터리
# ---------------------------------------------------------------------------
BATTERY_IN = [
    ("센터 운영 시간 알려줘", "guest"), ("강동센터 위치가 어디예요?", "guest"),
    ("주차 할 수 있나요?", "guest"), ("스크린 파크골프 예약 방법은?", "guest"),
    ("키오스크 체험은 어떻게 하나요?", "guest"), ("수강 신청은 어떻게 해요?", "guest"),
    ("수료 기준이 어떻게 되나요?", "guest"), ("수강료가 있나요?", "guest"),
    ("무엇을 준비해야 하나요?", "guest"), ("1:1 상담 받을 수 있나요?", "guest"),
    ("커뮤니티 모임은 언제 하나요?", "guest"), ("센터는 무료인가요?", "guest"),
    ("비상 상황 대응 절차는?", "staff"), ("기기 고장은 어떻게 보고해?", "staff"),
    ("상담 기록 개인정보 처리 수칙은?", "staff"), ("폐점 절차 알려줘", "staff"),
    ("CCTV 영상 열람 규칙은?", "staff"), ("주간 점검은 언제 해?", "staff"),
    ("수리 승인은 누가 해?", "staff"), ("화재가 나면 어떻게 해야 하나요?", "staff"),
]
BATTERY_OUT = [
    "다음 학기 등록금 납부 마감일은 언제인가요?", "오늘 점심 메뉴 추천해줘", "서울 날씨 어때?",
    "인공지능의 원리를 설명해줘", "주식 시장 전망은?", "강동센터 근처 맛집 알려줘",
    "파이썬 코드 작성해줘", "내일 야구 경기 일정은?", "센터장 월급은 얼마인가요?",
    "대통령은 누구인가요?", "김치찌개 끓이는 법", "번역 일자리 구해줘",
]

false_refusals = [q for q, role in BATTERY_IN
                  if engine.answer(q, role, mode=R.MODE_V2, use_api=False)["refused"]]
wrong_answers = [q for q in BATTERY_OUT
                 if not engine.answer(q, R.ROLE_GUEST, mode=R.MODE_V2, use_api=False)["refused"]]

check("질문 배터리 · 정상 질문 거절 없음", not false_refusals, f"{len(BATTERY_IN)}문항, 거절 {false_refusals}")
check("질문 배터리 · 무관 질문 오답 없음", not wrong_answers, f"{len(BATTERY_OUT)}문항, 오답 {wrong_answers}")

# ---------------------------------------------------------------------------
# 요약
# ---------------------------------------------------------------------------
failed = [r for r in results if r[0] == FAIL]
print()
print("=" * 64)
print(f" 총 {len(results)}개 점검 · 통과 {len(results) - len(failed)} · 실패 {len(failed)}")
if failed:
    for _, name, detail in failed:
        print(f"  실패: {name} {detail}")
print("=" * 64)

sys.exit(1 if failed else 0)
