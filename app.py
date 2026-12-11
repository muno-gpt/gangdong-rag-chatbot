"""
서울디지털동행플라자 강동센터 · 스마트 안내 챗봇 - Flask 웹 서버
====================================================================

  python app.py

  · GEMINI_API_KEY(또는 GOOGLE_API_KEY) → gemini-2.5-flash 로 답변
  · 없으면 OPENAI_API_KEY → gpt-4o-mini
  · 둘 다 없으면 Mock 답변 (키 없이도 시연 가능)
  · 같은 폴더의 .env 파일을 자동으로 읽습니다.

  · GET  /               안내 챗봇 화면
  · GET  /api/status     인덱스·모델 상태
  · GET  /api/docs       문서 목록과 역할별 열람 가능 여부
  · POST /api/chat       질문 1건 처리 (role, mode)
  · POST /api/compare    같은 질문을 v1·v2로 각각 처리해 비교
  · POST /api/upload     PDF 추가 업로드 (권한 등급 지정)
"""

from __future__ import annotations

import os
import re
import time
import unicodedata
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

try:  # .env 파일이 있으면 읽어 옵니다 (없어도 동작)
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:  # python-dotenv 미설치 시 무시
    pass

import rag_engine as rag
from rag_engine import (
    DEFAULT_THRESHOLD,
    MODE_V1,
    MODE_V2,
    ROLE_GUEST,
    ROLE_STAFF,
    RagEngine,
    engine_info,
)

BASE_DIR = Path(__file__).resolve().parent
DOCS_DIR = BASE_DIR / "docs"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10MB

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
app.config["JSON_AS_ASCII"] = False
try:  # Flask 2.2+ 에서는 JSON 제공자 설정으로 한글을 그대로 내보냅니다.
    app.json.ensure_ascii = False
except Exception:
    pass

ENGINE = RagEngine(DOCS_DIR)

ROLES = {ROLE_GUEST, ROLE_STAFF}
MODES = {MODE_V1, MODE_V2}


# ---------------------------------------------------------------------------
# 화면
# ---------------------------------------------------------------------------

@app.get("/")
def index():
    return render_template("index.html")


# ---------------------------------------------------------------------------
# 상태·문서 목록
# ---------------------------------------------------------------------------

@app.get("/api/status")
def api_status():
    status = ENGINE.status()
    status.update({
        "role_labels": rag.ROLE_LABELS,
        "intents": rag.INTENT_LABELS,
        "gemini_ready": bool(rag.gemini_api_key()),
        "openai_ready": bool(rag.openai_api_key()),
    })
    return jsonify(status)


@app.get("/api/docs")
def api_docs():
    role = request.args.get("role", ROLE_GUEST)
    if role not in ROLES:
        role = ROLE_GUEST
    docs = ENGINE.docs_for_role(role)
    return jsonify({
        "role": role,
        "role_label": rag.ROLE_LABELS[role],
        "documents": docs,
        "accessible": sum(1 for d in docs if d["allowed"]),
    })


# ---------------------------------------------------------------------------
# 질의응답
# ---------------------------------------------------------------------------

def _read_question(payload) -> tuple[str, str, str, float | None]:
    role = (payload.get("role") or ROLE_GUEST).strip()
    mode = (payload.get("mode") or MODE_V2).strip()
    question = (payload.get("question") or "").strip()

    if role not in ROLES:
        raise ValueError("role은 guest 또는 staff 이어야 합니다.")
    if mode not in MODES:
        raise ValueError("mode는 v1 또는 v2 이어야 합니다.")
    if not question:
        raise ValueError("질문을 입력해 주세요.")
    if len(question) > 500:
        raise ValueError("질문은 500자 이내로 입력해 주세요.")

    threshold = payload.get("threshold")
    if threshold is not None:
        try:
            threshold = float(threshold)
        except (TypeError, ValueError):
            threshold = None
        else:
            threshold = min(max(threshold, 0.0), 1.0)

    return question, role, mode, threshold


@app.post("/api/chat")
def api_chat():
    payload = request.get_json(silent=True) or {}
    try:
        question, role, mode, threshold = _read_question(payload)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    try:
        result = ENGINE.answer(question, user_role=role, mode=mode, threshold=threshold)
    except Exception as exc:  # 엔진 오류는 화면에 메시지로 전달
        app.logger.exception("chat failed")
        return jsonify({"ok": False, "error": f"처리 중 오류가 발생했습니다: {type(exc).__name__}"}), 500

    return jsonify({"ok": True, **result})


@app.post("/api/compare")
def api_compare():
    """시연용: 같은 질문을 v1(개선 전)과 v2(개선 후)로 각각 처리합니다."""
    payload = request.get_json(silent=True) or {}
    try:
        question, role, _, threshold = _read_question({**payload, "mode": MODE_V2})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    started = time.time()
    v1 = ENGINE.answer(question, user_role=role, mode=MODE_V1, threshold=threshold)
    v2 = ENGINE.answer(question, user_role=role, mode=MODE_V2, threshold=threshold)

    return jsonify({
        "ok": True,
        "question": question,
        "role": role,
        "role_label": rag.ROLE_LABELS[role],
        "v1": v1,
        "v2": v2,
        "elapsed_ms": int((time.time() - started) * 1000),
    })


# ---------------------------------------------------------------------------
# PDF 업로드
# ---------------------------------------------------------------------------

def _safe_filename(name: str) -> str:
    """한글 파일명을 살리면서 경로·특수문자만 정리합니다.

    macOS의 브라우저는 업로드 파일명을 자모 분리(NFD)로 보내기도 합니다.
    저장 전에 NFC로 맞춰, 이름이 플랫폼마다 다르게 보이거나 업로드 때 붙이는
    '공개'·'비공개' 접미사와 판별 결과가 어긋나는 일을 막습니다.
    """
    name = unicodedata.normalize("NFC", Path(name).name)
    name = re.sub(r"[^\w가-힣 .\-()]", "_", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name or "upload.pdf"


@app.post("/api/upload")
def api_upload():
    if "file" not in request.files:
        return jsonify({"ok": False, "error": "PDF 파일을 선택해 주세요."}), 400

    upload = request.files["file"]
    filename = _safe_filename(upload.filename or "")
    if not filename.lower().endswith(".pdf"):
        return jsonify({"ok": False, "error": "PDF 파일만 업로드할 수 있습니다."}), 400

    access = request.form.get("access", "staff")
    if access not in {"all", "staff"}:
        access = "staff"

    # 접근 등급을 파일 이름에 드러내 엔진이 그대로 인식하게 합니다.
    # (_safe_filename이 NFC로 맞춰 두었으므로 '공개'·'비공개'가 확실히 떼어집니다.)
    stem = Path(filename).stem
    stem = re.sub(r"[_\-]?(공개|비공개)$", "", stem).strip() or "업로드"
    suffix = "공개" if access == "all" else "비공개"
    target = DOCS_DIR / f"{stem}_{suffix}.pdf"

    counter = 2
    while target.exists():
        target = DOCS_DIR / f"{stem}({counter})_{suffix}.pdf"
        counter += 1

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    upload.save(target)

    try:
        ENGINE.reload()
    except Exception as exc:
        target.unlink(missing_ok=True)
        ENGINE.reload()
        app.logger.exception("upload reload failed")
        return jsonify({"ok": False, "error": f"PDF를 읽지 못했습니다: {type(exc).__name__}"}), 400

    if not any(doc["filename"] == target.name for doc in ENGINE.documents):
        target.unlink(missing_ok=True)
        ENGINE.reload()
        return jsonify({"ok": False, "error": "PDF에서 글자를 추출하지 못했습니다. (스캔 이미지 PDF는 지원하지 않습니다.)"}), 400

    return jsonify({
        "ok": True,
        "filename": target.name,
        "access": access,
        "documents": ENGINE.docs_for_role(ROLE_STAFF),
        "status": ENGINE.status(),
    })


# ---------------------------------------------------------------------------
# 오류 처리
# ---------------------------------------------------------------------------

@app.errorhandler(RequestEntityTooLarge)
def too_large(_):
    return jsonify({"ok": False, "error": f"파일은 {MAX_UPLOAD_BYTES // (1024 * 1024)}MB 이하만 업로드할 수 있습니다."}), 413


@app.errorhandler(404)
def not_found(_):
    return jsonify({"ok": False, "error": "요청한 경로를 찾을 수 없습니다."}), 404


@app.errorhandler(500)
def server_error(_):
    return jsonify({"ok": False, "error": "서버 오류가 발생했습니다."}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5001"))
    info = engine_info()
    if info["engine"] == "gemini":
        mode_line = f"Gemini 실시간 호출 · {info['model']} (Google AI Studio)"
    elif info["engine"] == "openai":
        mode_line = f"OpenAI 실시간 호출 · {info['model']}"
    else:
        mode_line = "Mock (GEMINI_API_KEY · OPENAI_API_KEY 없음)"

    print("=" * 62)
    print(" 서울디지털동행플라자 강동센터 · 스마트 안내 챗봇")
    print(f" 문서 {len(ENGINE.documents)}건 / 청크 {len(ENGINE.chunks)}개 / 모델 {info['model']}")
    print(f" 활성 엔진: {info['engine']} ({info['engine_label']})")
    print(f" 답변 모드: {mode_line}")
    print(f" 임계값: {DEFAULT_THRESHOLD}")
    print(f" 주소: http://127.0.0.1:{port}")
    print("=" * 62)
    app.run(host="127.0.0.1", port=port, debug=False)
