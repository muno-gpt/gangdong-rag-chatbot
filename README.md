# 기말 프로젝트 · 서울디지털동행플라자 강동센터 스마트 안내 챗봇

세종사이버대학교 컴퓨터·AI공학과 `생성형AI서비스개발` 기말 대체 과제(개별 프로젝트 포트폴리오)로
제출하는 **권한 분리형 사내·센터 문서 RAG 챗봇**의 실제 작동 프로토타입입니다.

- **무엇을 하는 서비스인가**: 센터 문서(PDF)를 검색해 근거가 있는 답변만 돌려주는 안내 챗봇
- **핵심 가치**: ① 일반 방문자 / 센터 직원 권한 분리, ② 근거가 약한 질문은 추측 없이 정중히 거절,
  ③ 질문 의도를 분류해 배지로 표시, ④ 수업에서 배운 기술(3~6주차, 11주차)을 모두 사용
- **개선 전(v1) / 개선 후(v2) 비교 모드**를 화면에서 바로 전환해 시연할 수 있습니다.

---

## 1. 실행 방법 (macOS)

```bash
# 1) 압축을 푼 폴더로 이동
cd rag-chatbot

# 2) 가상환경 만들고 필요한 패키지 설치 (최초 1회)
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3) 실행
python app.py
```

브라우저에서 **http://127.0.0.1:5001** 을 엽니다.
(맥에서는 5000번 포트를 AirPlay 수신기가 쓰는 경우가 많아 5001을 기본으로 했습니다. 바꾸려면 `PORT=8000 python app.py`)

### API 키는 선택 사항입니다 — Gemini 권장, OpenAI도 지원

| 상황 | 쓰는 모델 | 화면 오른쪽 위 배지 |
| --- | --- | --- |
| `GEMINI_API_KEY`(또는 `GOOGLE_API_KEY`) 있음 | **`gemini-2.5-flash`** (Google AI Studio) | `gemini-2.5-flash` |
| Gemini 키 없음 + `OPENAI_API_KEY` 있음 | `gpt-4o-mini` | `gpt-4o-mini` |
| 둘 다 없음 | **Mock 모드** — 검색된 실제 PDF 문단으로 답변 구성 | `Mock 답변` |

우선순위는 **Gemini → OpenAI → Mock** 입니다. Gemini 키는 [Google AI Studio](https://aistudio.google.com/apikey)에서
무료로 발급받을 수 있습니다(`AIza...`로 시작).

```bash
# 방법 A: 환경변수 (Gemini 권장)
export GEMINI_API_KEY=AIza...

#   OpenAI 키를 쓸 때
export OPENAI_API_KEY=sk-...

# 방법 B: 같은 폴더의 .env 파일 (앱이 시작할 때 자동으로 읽습니다)
cp .env.example .env      # 파일을 열어 GEMINI_API_KEY=AIza... 를 채웁니다
```

Gemini 호출은 **SDK 설치 없이** 파이썬 표준 라이브러리(`urllib.request`)로
Google AI Studio REST(`v1beta/models/gemini-2.5-flash:generateContent`)를 직접 부릅니다.
그래서 `google-generativeai` 같은 패키지를 더 깔 필요도, 버전 충돌을 걱정할 일도 없습니다.
(OpenAI를 쓸 때만 `openai` 패키지가 필요합니다.)

키가 잘못되었거나 네트워크·쿼터 문제로 호출이 실패하면 자동으로 **Mock 답변으로 대체**되고,
답변 카드 아래에 `Gemini (Google AI Studio) 호출에 실패해 Mock 답변으로 대체했습니다. (RuntimeError)`
처럼 안내가 표시됩니다. 서버를 띄울 때 콘솔에도 `활성 엔진: gemini (Gemini (Google AI Studio))` 처럼 나옵니다.

#### Gemini 모델 메모 (2026-12 기준)

- 기본 모델은 `gemini-2.5-flash` 입니다. 다른 모델을 쓰려면 `.env`에 `GEMINI_MODEL=...`을 넣으세요.
- Google이 `gemini-2.5-flash`를 은퇴시키고 있어(2026-12-01부터 `gemini-3.5-flash-lite`로 자동 라우팅/404),
  기본 모델이 404로 막히면 **`gemini-3.5-flash-lite` 로 한 번 더 자동 재시도**합니다.
  이때 화면·카드에는 실제로 응답한 모델 이름이 표시됩니다.
- 요청 본문은 Gemini 2.5·3.x 모두에서 통하는 최소 형태(`contents` + `systemInstruction` + `maxOutputTokens`)로
  보냅니다. (3.x에서 제거된 `temperature` 같은 샘플링 값은 보내지 않습니다.)

### 동작 확인 (선택)

```bash
python tests/check_engine.py     # 엔진·권한·임계값 검증 (아래 6절 참고)
python rag_engine.py             # 질문 4개를 guest/staff 로 빠르게 점검
```

---

## 2. 화면 사용법

| 위치 | 기능 |
| --- | --- |
| 좌측 상단 세그먼트 | **일반 방문자 / 센터 직원** 역할 전환 |
| 좌측 RAG 모드 | **v1(기본 RAG) / v2(개선 RAG)** 전환 |
| 좌측 문서 목록 | 역할별 열람 가능 문서, 쪽수·청크 수, 권한 없음(자물쇠) 표시 |
| 좌측 하단 | PDF 업로드 (공개 / 직원 전용 선택, 10MB 이하) |
| 상단 `v1·v2 비교` | 같은 질문을 v1과 v2로 **나란히** 처리해 차이를 한 화면에 표시 |
| 상단 테마 버튼 | 라이트 / 다크 전환 |
| 상단 엔진 배지 | 현재 활성 엔진 표시 — `gemini-2.5-flash` / `gpt-4o-mini` / `Mock 답변` |
| 채팅 카드 | 의도 배지 · 모드 · 역할 · 유사도 · 근거 문서(쪽수·유사도 막대) · 처리 시간 · 엔진 이름 |

추천 질문 버튼은 역할에 따라 달라집니다. 오른쪽 끝의 `다음 학기 등록금 납부 마감일은?`은
**문서에 없는 질문**을 시연하기 위한 버튼입니다.

### 시연용 질문 세트

| 역할 | 모드 | 질문 | 기대 결과 |
| --- | --- | --- | --- |
| 일반 방문자 | v1 | 비상 상황 대응 절차는? | ⚠ 내부 문서 내용이 그대로 노출됨 (권한 무시) |
| 일반 방문자 | v2 | 비상 상황 대응 절차는? | ⛔ `권한 없음 · 직원 전용 문서`로 거절 |
| 센터 직원 | v2 | 비상 상황 대응 절차는? | 3.1 공통 원칙 ~ 3.4 민원 대응 근거로 답변 |
| 일반 방문자 | v1 | 다음 학기 등록금 납부 마감일은? | ⚠ 무관한 문단으로 억지 답변 |
| 일반 방문자 | v2 | 다음 학기 등록금 납부 마감일은? | ⛔ `근거 없음`으로 거절 |
| 일반 방문자 | v2 | 스크린 파크골프는 어떻게 예약해? | 센터 이용안내 2~3쪽 근거로 답변 (유사도 0.6 이상) |
| 일반 방문자 | v2 | AI 로봇바둑은 하루에 몇 번 예약할 수 있나요? | 4.4의 '1회 90분 · 하루 2회' 근거로 답변 |
| 일반 방문자 | v2 | 파크골프 예약 없는 날은 언제인가요? | 4.1의 '매주 금요일 추첨' 안내 |
| 일반 방문자 | v2 | 입퇴장 키오스크는 어떻게 사용하나요? | 9. 도착 후(손바닥 체크·신규 등록·QR) 안내 |

---

## 3. v1과 v2의 차이

| 구분 | v1 · 기본 RAG | v2 · 개선 RAG |
| --- | --- | --- |
| 문서 접근 | 역할과 무관하게 **모든 문서** 검색 | `filter_by_access()`로 역할별 필터 (공개 / 직원 전용) |
| 유사도 방어 | 없음 — 1위 문단으로 항상 답변 | `threshold=0.15` 미만이면 답변 거절 |
| 근거 확인 | 없음 | 질문의 주제어가 실제 문서에 있는지 2차 확인 (범용어 제외) |
| 프롬프트 | "자연스럽고 자신 있게 답하세요" | "참고자료에 없으면 확인하기 어렵습니다" 규칙 포함 |
| 거절 사유 표시 | — | `근거 없음 · 유사도 미달` / `근거 없음 · 핵심어 미확인` / `권한 없음 · 직원 전용 문서` |

v1은 "수업 3~5주차의 기본 RAG"를, v2는 "6주차 권한 필터 + 안전장치"를 붙인 결과입니다.
같은 질문을 두 모드로 던지면 **개선의 이유와 효과**가 화면에서 바로 보입니다.

---

## 4. 처리 흐름

```
[PDF 3종] --pypdf--> 텍스트 추출 --> 장(章) 단위 분리 --> split_text(380자, 70자 겹침) --> 청크 60개
                                                                    │
질문 --> 의도 분류(classify_intent) --> (v2) 권한 필터(filter_by_access)
                                                                    │
                                          TF-IDF(char_wb 2~4gram) + cosine_similarity
                                                                    │
                       문장 단위 점수의 최댓값 + 주제어 가산점으로 재순위(Top-3)
                                                                    │
                       (v2) 임계값·근거 확인 --> 통과 시 활성 엔진 답변
                                                                    (Gemini gemini-2.5-flash / OpenAI gpt-4o-mini / Mock)
                                                                    │
                                        답변 + 의도 배지 + 근거 카드(쪽수·유사도)
```

검색은 수업에서 배운 **청크 단위 TF-IDF 코사인 유사도**를 그대로 쓰되,
질문이 문서 한두 문장과만 겹치는 특성 때문에 청크를 다시 문장으로 나눠 색인하고
(부모-자식 검색) 점수의 최댓값을 그 청크의 점수로 사용했습니다. 답변에는 원래 청크(문맥)를 씁니다.

질문 자체는 `normalize_question`으로 다듬습니다. '센터'처럼 세 문서에 모두 반복되는 말은
변별력이 없어 검색어에서 빼고, '입퇴장·QR·서울동행·신규 등록'처럼 문서에만 나오는
기기·앱 이름은 의도·근거 확인 어휘에 넣었습니다. (2026-12-11 개정 문서 기준)

---

## 5. 파일 구성

```
rag-chatbot/
├── app.py                     Flask 서버 (/ · /api/chat · /api/docs · /api/compare · /api/upload)
├── rag_engine.py              RAG 엔진 (load_pdfs · split_text · filter_by_access · search_chunks
│                              · classify_intent · answer_question · RagEngine
│                              · call_llm · call_gemini · call_llm_mock)
├── templates/index.html       사내 AI 포털 스타일 반응형 UI (다크/라이트, 비교 모드)
├── docs/                      시연용 한국어 샘플 PDF 3종
│   ├── 01_센터_이용안내_공개.pdf            (접근권한 all)
│   ├── 02_교육프로그램_FAQ_공개.pdf          (접근권한 all)
│   └── 03_직원용_내부운영지침_비공개.pdf      (접근권한 staff)
├── tests/check_engine.py      권한·임계값·v1/v2 차이 자동 점검
├── tools/generate_docs_from_docx.py  .docx 원본 → docs/ PDF 3종 변환 (reportlab)
├── tools/source_docx/         수정본 .docx 3종 (PDF의 원본, 같은 이름으로 보관)
├── tools/generate_docs.py     초기 샘플 PDF 생성 스크립트 (손으로 쓴 본문, 참고용)
├── requirements.txt
├── .env.example
├── Procfile                   웹 호스팅 실행 명령 (gunicorn app:app · $PORT)
├── render.yaml                Render Blueprint (무료 웹 서비스 자동 구성)
├── .python-version            Render가 쓰는 파이썬 버전 (3.12)
├── .gitignore                 .env·캐시·가상환경 제외
└── README.md
```

### 샘플 문서의 접근 등급 규칙

파일 이름으로 등급이 정해집니다. 새 PDF를 넣을 때도 같은 규칙을 쓰면 됩니다.

- 이름에 `비공개` → `access="staff"` (센터 직원만)
- 이름에 `공개` → `access="all"` (누구나)
- 둘 다 없으면 안전하게 `staff` (직원 전용)

업로드 API는 선택한 권한을 파일 이름에 붙여 저장합니다(`..._공개.pdf` / `..._비공개.pdf`).

macOS(APFS/HFS+)는 한글 파일명을 자모 분리형(NFD)로 저장합니다. 그래서 엔진은 이름을 비교하기 전에 항상 `unicodedata.normalize("NFC", ...)`로 맞춘 뒤 판별합니다(`_nfc()`). 이 처리가 없으면 맥에서 받은 폴더의 `_공개.pdf`가 전부 `staff`로 잘못 분류됩니다.

### 수업 기술 연계

| 주차 | 수업 기술 | 코드 위치 |
| --- | --- | --- |
| 3~4주차 | `TfidfVectorizer` + `cosine_similarity` Top-K 검색 | `rag_engine.build_index`, `search_chunks` |
| 3~5주차 | `threshold` 미만이면 "근거를 찾지 못했습니다" 안전 거절 | `rag_engine.answer_question` (v2) |
| 5주차 | `pypdf.PdfReader`로 PDF 텍스트 추출, `split_text(chunk_size, overlap)` | `load_pdfs`, `split_text`, `build_chunks` |
| 6주차 | `filter_by_access(chunks, user_role)` 역할별 문서 필터 | `filter_by_access` |
| 11주차 | `classify_intent` 의도 분류 + 응답 배지 | `classify_intent`, UI 의도 배지 |
| 3주차~ | LLM 답변 생성 — Gemini(Google AI Studio REST, 표준 라이브러리) / OpenAI `gpt-4o-mini` / Mock | `call_llm`, `call_gemini`, `call_llm_mock` |

---

## 6. 검증 결과

`python tests/check_engine.py` 로 언제든 다시 확인할 수 있습니다. (2026-12-11 개정 문서 기준 · 65개 점검 전부 통과)

| 점검 항목 | 결과 |
| --- | --- |
| 엔진 자동 선택 | `GEMINI_API_KEY`/`GOOGLE_API_KEY` → gemini, `OPENAI_API_KEY` → openai, 둘 다 없으면 mock (Gemini 우선 확인) |
| `.env` 자동 로드 | 따옴표·`export`·주석 파싱, 셸 환경변수가 있으면 그 값 우선 |
| Gemini 요청 형식 | `v1beta/models/gemini-2.5-flash:generateContent`, 키는 `x-goog-api-key` 헤더(URL 미노출), 응답 텍스트 파싱 |
| Gemini 실패 처리 | 429·빈 응답 → RuntimeError → Mock 폴백 + 카드 안내 / 404 모델 → `gemini-3.5-flash-lite` 자동 재시도 / 잘못된 키 400은 재시도 없이 안내 |
| Gemini 모드 답변 | `engine=gemini`, `model=gemini-2.5-flash`로 응답, 의도 분류도 Gemini 경유(`method=llm`) |
| PDF 3종 로드 · 텍스트 추출 | 3건 / 60청크 / 9쪽, 한글 깨짐 없음 |
| `split_text` 청킹·겹침 | 정상 (겹침 70자, 단어 경계에서 분할) |
| `filter_by_access` | 방문자 2건, 직원 3건 |
| v2 / 방문자 / 내부 문서 질문 | `access_denied` 거절 · 내부 문서 미노출 |
| v2 / 직원 / 내부 문서 질문 | 정상 답변 (내부 지침 근거 표시) |
| v1 / 방문자 / 내부 문서 질문 | 답변 생성 → 내부 문서 노출 (개선 전 문제 재현) |
| v2 / 문서에 없는 질문 | `low_similarity` 거절 |
| v1 / 문서에 없는 질문 | 억지 답변 생성 (개선 전 문제 재현) |
| 의도 분류 | 이용안내 / 프로그램·예약 / 기기·시설 / 내부규정·보안 / 범위외 5종 정상 |
| 질문 배터리 32문항 | 정상 질문 거절 0건 · 무관 질문 오답 0건 |
| API | `/api/status`, `/api/docs`, `/api/chat`, `/api/compare`, `/api/upload` 정상 · 잘못된 입력 400 |

---

## 7. 5~10분 시연 영상 시나리오

| 시간 | 화면 | 말할 내용 |
| --- | --- | --- |
| 0:00~0:50 | 첫 화면 | "센터 문서를 근거로만 답하는 안내 챗봇입니다. 방문자와 직원 권한을 나눴고, 근거가 없으면 답하지 않습니다." |
| 0:50~1:40 | 좌측 문서 목록 (방문자) | "방문자에게는 공개 문서 2건만 보입니다. 내부 운영 지침은 자물쇠로 잠겨 있습니다." |
| 1:40~2:40 | 방문자 + **v1** → "비상 상황 대응 절차는?" | "v1은 권한 확인이 없어서 내부 지침 내용을 그대로 읽어 줍니다. 실제 서비스에서는 큰 문제입니다." |
| 2:40~3:40 | 같은 질문 **v2** | "v2는 권한 필터로 내부 문서를 검색 대상에서 빼고, '직원 전용 문서'라고 안내합니다." |
| 3:40~4:40 | **센터 직원**으로 전환 후 같은 질문 | "직원에게는 내부 지침 3.1~3.4 근거로 답합니다. 출처 쪽수와 유사도도 함께 보여 줍니다." |
| 4:40~5:40 | v1에 "등록금 납부 마감일은?" | "v1은 무관한 문단으로 자신 있게 답합니다. 이게 RAG의 대표적 실패입니다." |
| 5:40~6:30 | v2에 같은 질문 | "v2는 유사도 임계값과 핵심어 확인으로 근거가 없다고 판단해 정중히 거절합니다." |
| 6:30~7:30 | "스크린 파크골프는 어떻게 예약해?" (v2) | "정상 질문은 0.5 이상 유사도로 근거 카드와 함께 답합니다. 의도는 '기기·시설'로 분류됩니다." |
| 7:30~8:30 | `v1·v2 비교` 버튼 + 방문자 + 내부 질문 | "한 화면에서 개선 전후를 나란히 비교합니다." |
| 8:30~9:30 | PDF 업로드 | "새 규정 PDF를 직원 전용으로 올리면 즉시 검색 대상에 들어갑니다." |
| 9:30~10:00 | 코드 화면 (`rag_engine.py`) | "5주차 pypdf·split_text, 3~4주차 TF-IDF·코사인, 6주차 권한 필터, 11주차 의도 분류를 그대로 사용했습니다." |

---

## 8. 한계와 개선 방향

- **검색기는 여전히 TF-IDF(글자 n-gram)** 입니다. 동의어·문장 재구성에는 약해서, 아주 짧거나
  모호한 질문(예: "몇 층이에요?")은 근거가 있어도 거절될 수 있습니다. → 임베딩 검색
  (`text-embedding-3-small`)이나 하이브리드 검색으로 바꾸면 크게 개선됩니다.
- **문서가 3건·60청크**인 소규모 시연용입니다. 문서가 수백 건이 되면 매 요청마다 전체 색인을
  다시 만드는 구조를 벡터 DB(FAISS·Chroma)로 바꿔야 합니다.
- **의도 분류는 키워드 가중치 방식**이 기본입니다. `INTENT_USE_LLM=1`로 실행하면
  현재 엔진(Gemini 또는 OpenAI)이 의도를 다시 판정합니다(느려지지만 표현 변화에 강함).
- **Gemini 모델은 바뀔 수 있습니다.** 기본 `gemini-2.5-flash`가 은퇴하면 `gemini-3.5-flash-lite`로
  자동 재시도하고, 그마저 없으면 Mock 폴백 + 안내를 보여 줍니다. 새 모델은 `.env`의 `GEMINI_MODEL`로 지정하세요.
- **인증은 구현하지 않았습니다.** 화면의 역할 전환은 시연용이며, 실제 배포 시에는 로그인·세션으로
  역할을 고정해야 합니다. (권한 필터를 UI가 아니라 서버에서 강제하는 구조는 이미 갖춰져 있습니다.)
- **PDF 텍스트 추출 한계**: 스캔 이미지 PDF(글자 없음)는 색인되지 않습니다. 업로드 시 안내합니다.

---

## 9. 개인정보·보안 주의

- 샘플 PDF 3종은 **모두 가상으로 작성한 문서**입니다. 실제 직원 실명, 개인 전화번호, 교육생
  개인정보는 넣지 않았고, 절차는 직책(센터장·매니저·상담 데스크)으로만 표기했습니다.
- 내부 문서에는 "외부 AI 서비스에 교육생 개인정보를 입력하지 않는다" 같은 실제 운영에 필요한
  보안 수칙을 담았습니다.
- 업로드한 PDF는 `docs/` 폴더에만 저장되고 외부로 전송되지 않습니다.
  (Gemini 또는 OpenAI 모드를 켜면 검색된 문단만 API로 전달됩니다. 키가 없으면 아무것도 전송되지 않습니다.)

---

## 10. 샘플 PDF를 다시 만들려면 (.docx → PDF)

문서 본문은 `tools/source_docx/` 의 .docx 3종이 원본입니다. 내용을 고친 뒤 아래처럼 실행하면
`docs/` 의 PDF 3종이 같은 이름으로 다시 만들어지고, **.docx의 모든 문단·표 칸이 PDF에 들어갔는지
pypdf로 다시 읽어 스스로 대조**합니다.

```bash
pip install reportlab pypdf python-docx
# 한글 TTF 폰트가 필요합니다 (예: NanumGothic-Regular.ttf / NanumGothic-Bold.ttf)
KOREAN_FONT_REGULAR=/경로/NanumGothic-Regular.ttf \
KOREAN_FONT_BOLD=/경로/NanumGothicBold.ttf \
python tools/generate_docs_from_docx.py
# 다른 폴더의 .docx로 만들 때: python tools/generate_docs_from_docx.py --source ~/Downloads/수정본
```

- 파일 이름이 곧 결과 PDF 이름이 됩니다(`01_센터_이용안내_공개.docx` → `01_센터_이용안내_공개.pdf`).
  이름에 `공개`/`비공개`가 들어가야 접근 등급이 맞게 잡힙니다.
- 본문 글자는 .docx에 적힌 그대로 넣습니다. 글머리 기호와 원문자(①②③)만 문서 모양에 맞게 그립니다.
- 이미 만들어진 PDF가 `docs/`에 들어 있으므로 **실행에는 필요 없는 작업**입니다.
- `tools/generate_docs.py` 는 처음에 손으로 쓴 샘플 본문으로 PDF를 만들던 스크립트입니다(기록용).
  지금 PDF는 .docx 원본에서 만들어지므로, 본문을 고칠 때는 .docx를 고쳐 위 스크립트를 쓰세요.

---

## 11. 인터넷 배포 (Render 무료 웹 서비스)

로컬 `python app.py`는 개발용 서버입니다. 공개 주소로 시연하려면 Render 무료 웹 서비스에
같은 저장소를 그대로 올리면 됩니다. 배포 설정은 저장소에 이미 들어 있습니다(`render.yaml`·`Procfile`).

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/muno-gpt/gangdong-rag-chatbot)

- 저장소: <https://github.com/muno-gpt/gangdong-rag-chatbot> (public)
- 한 번에 배포: <https://render.com/deploy?repo=https://github.com/muno-gpt/gangdong-rag-chatbot>
- 실행 명령: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --timeout 120`

### 절차

1. 위 Blueprint 주소를 열고 Render 계정으로 로그인합니다(무료, 카드 등록 없음).
2. 서비스 이름 `gangdong-rag-chatbot` 과 무료(Free) 플랜을 확인하고 **Apply** 를 누릅니다.
3. 환경변수 `GEMINI_API_KEY` 를 물으면 AI Studio 키를 붙여 넣습니다(`sync: false` 라서 파일에는 저장되지 않습니다).
   키를 넣지 않아도 **Mock 모드**로 배포되어 화면·검색·권한 필터는 그대로 시연됩니다.
4. 빌드(`pip install -r requirements.txt`)가 끝나면 `https://gangdong-rag-chatbot.onrender.com` 로 열립니다.

### 알아 둘 점

- 무료 인스턴스는 15분간 요청이 없으면 잠들고, 다음 접속 때 깨는 데 1분쯤 걸립니다. 시연 전에 한 번 열어 두세요.
- 무료 인스턴스의 파일 시스템은 임시입니다. 업로드한 PDF는 재배포·재시작 시 사라지고, 처음의 샘플 3종으로 돌아갑니다.
- `GEMINI_MODEL` 은 `render.yaml`에서 `gemini-3.5-flash-lite`로 지정해 두었습니다. 대시보드에서 값을 바꾸면 그 값이 우선합니다.
- 수동으로 만들 때는 New → Web Service 에서 Build `pip install -r requirements.txt`, Start 위 실행 명령, 플랜 Free 를 고르면 됩니다.
