# LearnBoost

원문 위에서 묻고 답하는 학습 작업 공간이다. PDF를 올리고 질문하면 문서에서 찾은 근거와 함께 답하고, 답의 인용을 누르면 원문의 그 자리가 형광펜으로 표시된다. 문서에 근거가 없으면 답을 지어내지 않고 보류한다.

2026-2 실전SW프로젝트(COSE457) 8팀.

## 할 수 있는 것

| | 기능 |
|---|---|
| S1 | PDF 업로드 → 출처가 붙은 답 → 기록 |
| S2 | 문장을 골라 질문 → 근거 구간 강조. 인용 형광펜은 문장 첫머리에서 시작해 문장 끝에서 끝남(그 쪽 안에서) |
| S3 | 근거가 없으면 보류("문서 내용으로만 답하기"를 끄면 일반 지식으로 답하고 그렇게 표시) |
| S4 | 인용한 자리에 짧은 필기, 헷갈려요 / 이해했어요 표시. 필기 목록은 「헷갈려요」만 걸러 볼 수 있고, 아직 헷갈리는 곳 최근 5곳은 다음 질문의 맥락으로 |
| S5 | 표 · 그림 영역을 끌어서 질문(비전 모델). 인용을 누르면 그 자리 옆 표 · 그림도 점선 테두리로 |
| S6 | 답에서 「대화 이어가기」로 옆 대화를 열고 닫으면 본 대화는 그 자리 그대로, 옆 문답은 그 자리 필기 아래에 붙음 |
| S7 | DOCX · PPTX를 올리면 PDF로 바꿔서 같은 방식으로 읽음(LibreOffice가 있을 때) |
| S8 | 필기(옆 대화 문답 포함)를 넣은 PDF 내려받기 |
| 그 밖에 | 작업 공간, 이어진 대화, 노트, 캔버스, 개념 정리(이해도), 기억, 답변 모델 고르기, 휴대폰 폭(390px) 화면 |

## 켜기

Python 3.12, [uv](https://docs.astral.sh/uv/), Node 20 이상이 필요하다.

```bash
cp .env.example .env      # LB_LLM_API_KEY, LB_EMBED_URL 을 채운다 (bge 재정렬로 돌릴 때만 LB_RERANK_URL)
scripts/run.sh            # http://127.0.0.1:8000  (처음엔 .venv 와 ui/dist 를, macOS면 OCR 도구도 만든다)
```

DOCX · PPTX를 받으려면 [LibreOffice](https://www.libreoffice.org/)를 깐다(`soffice`가 PATH에 있거나 macOS 기본 위치면 찾는다. 없으면 PDF만 받는다).

서버는 127.0.0.1에만 열린다. 생성 · 임베딩 · 재정렬은 `.env`에 적은 엔드포인트(Furiosa RNGD)를 쓴다.
올린 파일, 검색 색인, 기록(SQLite)은 `data/` 아래에 쌓이고 git에는 올라가지 않는다.

## 구성

```
ui/        화면 (React, pdf.js)            ui/src, 빌드 결과 ui/dist
           색과 글꼴은 ui/src/tokens.css 한 곳에서 정한다(노트 블루 #2f5bd3, 형광펜 #ffe27a, Pretendard)
server/    API (FastAPI)                   app · documents · chat · concepts · records · prompts
lb/        문서 처리와 답 만들기            parse · index · retrieve · pipeline · generate · region · export · store
bench/     측정                            run · judge · metrics · report
tests/     서버 테스트 (엔드포인트 없이)
```

| 단계 | 구현 | 위치 |
|---|---|---|
| Convert | DOCX · PPTX는 올릴 때 LibreOffice 헤드리스로 PDF로 바꿈(한 번에 하나, 원본은 남기지 않음) | `lb/convert.py` |
| Parse | PyMuPDF 블록, 좌표는 쪽 기준 0–1로 정규화. 글자 층이 없는 쪽은 macOS Vision OCR로 읽음(맥에서만). OCR은 쪽 묶음을 읽기 프로세스 여러 개(기본 4)에 나눠 글자 층 있는 쪽을 읽는 동안 함께 돈다 | `lb/parse.py` · `tools/vision_ocr.swift` |
| Chunk | 한 쪽 안에서 블록을 ~700자로 묶음. 쪽을 넘지 않음 | `lb/parse.py` |
| Index | BGE-M3 dense + BM25(Kiwi 형태소), 문서별. 원격 임베딩은 32개 묶음을 동시에 4개까지 보내고, 그동안 형태소를 나눈다(묶음은 차례로 보낼 때와 같음) | `lb/index.py` |
| Retrieve | dense 30 + BM25 30 → RRF → Qwen3-Reranker-8B로 20개 재정렬 → 상위 5 (`LB_RERANKER=bge`면 bge-reranker-v2-m3) | `lb/retrieve.py` |
| Gate | 재정렬 최고 점수 < τ(0.01)면 생성 없이 보류 | `lb/pipeline.py` |
| Generate | 질문 유형별 설명 틀 + [n] 인용 | `lb/generate.py` |
| Ground | 인용 [n]의 앞 문장과 겹치는 블록만 강조 좌표로. 그 블록 옆의 표(표 찾기) · 그림(이미지 · 도형 묶음)과, 블록이 「[그림1]에서처럼」처럼 캡션 번호로 가리키는 표 · 그림은 테두리 영역으로 — 답의 출처 쪽이 처음 나올 때 찾고 기억해 둔다(쪽당 30–100ms라 색인 때 모든 쪽을 보지 않는다) | `lb/generate.py` · `lb/parse.py` · `server/chat.py` |
| Store | SQLite. 작업 공간별 문서, 그리고 기록(대화 · 필기 · 노트 · 캔버스 · 기억 · 개념) | `lb/store.py` |

### API

| | |
|---|---|
| `GET /api/config` · `GET /api/health` | 고를 수 있는 모델 · 올릴 수 있는 형식, 생성 서버 연결 확인 |
| `GET /api/documents?workspace=` · `POST /api/documents` | 작업 공간의 문서 목록 · 업로드(PDF, LibreOffice가 있으면 DOCX · PPTX) |
| `GET /api/documents/{id}/file` · `/text` · `DELETE` · `POST …/index` | 원본 · 텍스트 · 삭제 · 다시 색인 |
| `POST /api/documents/{id}/annotated-file` | 필기(옆 대화 문답 포함)를 넣은 PDF |
| `POST /api/chat` | 한 번의 질문(ndjson 스트림: progress · delta · done) |
| `GET /api/records` · `POST /api/records` | 기록 불러오기 · 바뀐 것만 저장 |

기록은 서버에 있다. 화면은 처음에 한 번 불러오고, 바뀐 항목만 보낸다. 그래서 다른 브라우저에서 열어도 같은 대화와 필기가 보인다.
문서는 작업 공간마다 따로이고, 작업 공간을 지우면 그 문서와 기록도 함께 지워진다.

## 확인

```bash
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest -q        # 서버 43개, 엔드포인트 없이 (OCR 시험은 macOS, 변환 시험은 LibreOffice가 있을 때만)
cd ui && npm test                    # 화면 모듈 14개
```

앱을 켜 둔 채 브라우저로 끝까지 도는 시험(`ui`에서, 빈 저장소에 데모 PDF `이커머스의 진화와 소비자 후생.pdf`를 올린다고 가정):

```bash
BASE=http://127.0.0.1:8000 PDF=<파일> Q='<문서가 답하는 질문>' node e2e/smoke.mjs
BASE=… PDF=<데모 PDF> OUT=flow17.json node e2e/flow17.mjs              # 사용 흐름 17단계
BASE=… PDF=<데모 PDF> OUT=later.json PY=../.venv/bin/python [S7_DIR=<DOCX · PPTX와 questions.json이 든 폴더>] node e2e/later.mjs   # S4 · S5 · S6 · S7 · S8 건수
BASE=… PDF=<데모 PDF> OUT=mobile.json [WIDTH=390] node e2e/mobile.mjs  # 휴대폰 폭: 가로 넘침 없음, 사이드바 · 문서 보기 · 기억
```

GitHub Actions(`.github/workflows/ci.yml`)가 푸시와 PR마다 서버 시험 · 화면 빌드 · 화면 단위 시험을 돌린다. 키와 엔드포인트는 쓰지 않는다.

## 측정

Allganize RAG-Evaluation-Dataset-KO로 쟀다. 결과는 `results/REPORT.md`(평가 128문항)와 `results/DEV.md`(개발셋 비교)에 있다.
다시 재려면 문항과 PDF를 `data/allganize`에 두고 `scripts/regress.sh`를 돌린다(생성 약 125회 + 판정 약 120회 호출).

- τ와 설정은 개발셋(텍스트형 29문항)으로만 정했다. 평가셋으로는 고르지 않았다.
- 보류는 두 셋으로 잰다: 다른 분야 문서에 묻는 `eval_neg`, 같은 분야의 다른 문서에 묻는 `eval_negsame`(더 어렵다).
- 검색만 재기(생성 없음): `python -m bench.retr_eval --set eval --tag <이름>`.
- S2 인용 형광펜이 문장 중간에서 시작하거나 끝나는 건수(고치기 전과 뒤, 저장된 실행을 다시 읽어 생성 없음): `python -m bench.highlight_bounds --set dev --run <실행 폴더> --cache <검색 캐시 폴더>`.
- S5 표 · 그림 10문항(`s5`)에서 정답 쪽 인용 자리에 표 · 그림이 강조된 건수: `python -m bench.s5_regions --tag <이름> [--generate] [--shots]`(`--generate`가 없으면 생성 없이 검색 1위로).

설정 스위치(환경 변수, 기본값이 제출 판):

| 변수 | 기본 | 뜻 |
|---|---|---|
| `LB_RERANKER` | `qwen` | `bge`면 bge-reranker-v2-m3(`LB_RERANK_URL`) |
| `LB_OCR` | `auto` | `off`면 글자 층 없는 쪽을 읽지 않고 그런 PDF를 거절 |
| `LB_OCR_PROCS` | `4` | 색인 때 동시에 도는 OCR 읽기 프로세스 수 |
| `LB_EMBED_CONCURRENCY` | `4` | 색인 때 원격 임베딩 동시 요청 수(1에서 4, 1이면 예전처럼 하나씩) |
| `LB_INDEX_NORMALIZE` | `0` | 검색용 글자 정규화(재 봤으나 이득 없음) |
| `LB_NEIGHBOR_PAGES` | `0` | 쪽 경계 이웃 문단을 근거에 붙이기(재 봤으나 이득 없음) |
| `LB_CITE_RESELECT` | `0` | 재정렬 점수로 인용 문단 다시 고르기(재 봤으나 이득 없음) |
| `LB_SOFFICE` | (찾음) | LibreOffice `soffice` 실행 파일 경로 |
| `LB_SOFFICE_PROFILE` | `data/soffice` | 변환에 쓰는 LibreOffice 프로필 |
| `LB_HWP` | `0` | `1`이면 HWP · HWPX도 받음. 그 프로필에 H2Orestart 확장과 Java가 있어야 한다(없으면 글자가 깨진다) |
- 답은 τ를 끈 채로 만들고 재정렬 점수를 함께 저장한다. 그래서 τ는 나중에 다시 계산할 수 있다.

## 알려진 한계

- 글자 층이 없는 쪽(스캔)은 macOS에서만 OCR로 읽는다. 다른 환경에서는 그런 PDF를 업로드할 때 거절한다.
- 형광펜과 필기 자리에 쓰는 좌표를 PDF 쪽에서 읽기 때문에, DOCX · PPTX는 PDF로 바꾼 뒤에 읽는다. 쪽 나눔과 모양은 LibreOffice가 그린 대로이고 원본 파일은 남기지 않는다. HWP · HWPX는 기본으로 받지 않는다.
- 강조는 텍스트 블록 단위다. 영역 질문의 인용은 고른 영역이 아니라 검색된 문단을 가리킨다.
- 표 · 그림은 자리만 찾고 내용은 읽지 않는다. 쪽 머리의 장식 띠가 그림으로 잡히기도 한다.
- 정답 판정은 LLM이 한다. 사람이 다시 채점하지는 않았다.
- 한 사람이 쓰는 앱이다. 로그인이 없고, 두 창에서 같은 대화를 동시에 고치면 나중에 저장한 쪽이 남는다.
- 답이 길이 제한에 걸려 잘렸는지는 알리지 못한다.

## 팀원
- 이다솔
- 최도은

## 브랜치 규칙
- `main`: 배포 가능한 상태만 둔다
- `develop`: 통합 브랜치
- `feature/*`: 기능 개발. `develop`으로 PR을 올리고 1명 이상 리뷰 후 머지

## 협업 방식
대표 저장소를 각자 fork해서 작업하고, fork의 `feature/*` 브랜치에서 대표 저장소 `develop`으로 PR을 올린다.
작업 전에 fork를 동기화한다(Sync fork 또는 `git fetch upstream`).
