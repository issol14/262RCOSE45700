"""Paths and tunables. Environment variables override defaults."""
import os
from pathlib import Path

ROOT = Path(os.environ.get("LB_ROOT", Path(__file__).resolve().parent.parent))
DATA = ROOT / "data"
INDEX_DIR = Path(os.environ.get("LB_INDEX_DIR", DATA / "index"))
STORAGE = Path(os.environ.get("LB_STORAGE", DATA / "app"))

LLM_BASE_URL = os.environ.get("LB_LLM_BASE_URL", "http://127.0.0.1:8001/v1")
LLM_API_KEY = os.environ.get("LB_LLM_API_KEY", "local")
LLM_MODEL = os.environ.get("LB_LLM_MODEL", "cyankiwi/Qwen3-30B-A3B-Instruct-2507-AWQ-4bit")
EMBED_MODEL = os.environ.get("LB_EMBED_MODEL", "BAAI/bge-m3")
RERANK_MODEL = os.environ.get("LB_RERANK_MODEL", "BAAI/bge-reranker-v2-m3")
DEVICE = os.environ.get("LB_DEVICE", "cuda")
# remote embedding / reranking (OpenAI-style /v1/embeddings, Jina-style /v1/rerank); local models when unset
EMBED_URL = os.environ.get("LB_EMBED_URL")
RERANK_URL = os.environ.get("LB_RERANK_URL")
REMOTE_EMBED_MODEL = os.environ.get("LB_REMOTE_EMBED_MODEL", "furiosa-ai/bge-m3")
REMOTE_RERANK_MODEL = os.environ.get("LB_REMOTE_RERANK_MODEL", "furiosa-ai/bge-reranker-v2-m3")
# the bge endpoints need no key; the Qwen3 embedding / reranker sit behind the LLM endpoint's key
EMBED_API_KEY = os.environ.get("LB_EMBED_API_KEY")
RERANK_API_KEY = os.environ.get("LB_RERANK_API_KEY")
# Reranker (default qwen since 12/2): Qwen3-Reranker-8B on the course endpoint, with the LLM key. On Korean
# questions over English lecture slides it ranks the gold slide far better than bge and clears the abstain gate;
# on the Korean evaluation set it is level with bge. About +0.5 s per question (20 passages), +1.6 s for 60.
# LB_RERANKER=bge goes back to bge-reranker-v2-m3 at LB_RERANK_URL (or the local model when that is unset).
# The Qwen reranker has its own address (LB_QWEN_RERANK_URL), so an .env that names the bge endpoint in
# LB_RERANK_URL does not send Qwen requests there.
RERANKER = os.environ.get("LB_RERANKER", "qwen")
if RERANKER == "qwen":
    RERANK_URL = os.environ.get("LB_QWEN_RERANK_URL", "https://endpoint.access.furiosa.dev/v1/rerank")
    REMOTE_RERANK_MODEL = "furiosa-ai/Qwen3-Reranker-8B"
    RERANK_API_KEY = os.environ.get("LB_QWEN_RERANK_API_KEY") or os.environ.get("LB_LLM_API_KEY")

CHUNK_CHARS = int(os.environ.get("LB_CHUNK_CHARS", 700))   # target chunk length (Korean chars)
# Pages without a text layer (scans, text drawn as images) are read with OCR when a reader is available.
# "off" keeps the old behaviour; otherwise the macOS Vision reader at OCR_BIN is used if present.
OCR = os.environ.get("LB_OCR", "auto")
OCR_BIN = Path(os.environ.get("LB_OCR_BIN", DATA / "bin" / "vision_ocr"))
OCR_MIN_CHARS = 20       # a page with fewer extractable characters than this is OCR'd
OCR_DPI = 200
# Indexing runs its slow parts side by side: up to OCR_PROCS reader processes at once (a reader takes
# about a second to start, then a fraction of a second a page), and up to EMBED_CONCURRENCY embedding
# requests at once to a remote endpoint (4 at most).
OCR_PROCS = max(1, int(os.environ.get("LB_OCR_PROCS", 4)))
EMBED_CONCURRENCY = max(1, min(4, int(os.environ.get("LB_EMBED_CONCURRENCY", 4))))
# search-only text normalisation (lb/parse.py index_text); the reranker reads RERANK_FIELD
INDEX_NORMALIZE = os.environ.get("LB_INDEX_NORMALIZE", "0") == "1"   # off: no measured gain (11/23)
INDEX_SPACE_MIN = int(os.environ.get("LB_INDEX_SPACE_MIN", 8))   # 0 turns re-spacing off
RERANK_FIELD = os.environ.get("LB_RERANK_FIELD", "text")         # "text" or "index_text"
TOP_DENSE = 30
TOP_BM25 = 30
TOP_RERANK_IN = 20       # candidates passed to the reranker (per document)
MAX_RERANK_POOL = 60     # cap for a space with several documents
TOP_CONTEXT = 5          # passages given to the generator
ABSTAIN_TAU = float(os.environ.get("LB_ABSTAIN_TAU", 0.01))  # min reranker score to answer: just above the highest dev negative (0.005)
# S2 citation experiments (11/28), both off by default.
# NEIGHBOR_PAGES: also give the generator the chunk just across each passage's page edge.
# CITE_RESELECT: move a [n] to the passage the reranker finds supports its sentence better
# by at least CITE_RESELECT_MARGIN; otherwise the model's choice stays.
NEIGHBOR_PAGES = os.environ.get("LB_NEIGHBOR_PAGES", "0") == "1"
CITE_RESELECT = os.environ.get("LB_CITE_RESELECT", "0") == "1"
CITE_RESELECT_MARGIN = float(os.environ.get("LB_CITE_RESELECT_MARGIN", 0.1))

MAX_UPLOAD_MB = 50
# S7: DOCX · PPTX are turned into PDF with LibreOffice when it is installed (LB_SOFFICE names it when it
# is not on PATH); LB_HWP=1 also takes HWP · HWPX, which need the H2Orestart extension (README).
SOFFICE = os.environ.get("LB_SOFFICE")
SOFFICE_PROFILE = Path(os.environ.get("LB_SOFFICE_PROFILE", DATA / "soffice"))   # LibreOffice profile (and its extensions)
HWP = os.environ.get("LB_HWP", "0") == "1"

# Answer models a learner may pick per question.
# The configured default always comes first; the bench never reads this list.
_OFFERED = [
    ("furiosa-ai/gemma-4-31B-it-FP8-block", "Gemma 4 31B", "기본 · 근거 쪽을 가장 잘 고름"),
    ("furiosa-ai/EXAONE-4.5-33B-FP8", "EXAONE 4.5 33B", "한국어 질의와 긴 문서"),
    ("furiosa-ai/gpt-oss-120b", "GPT OSS 120B", "복잡한 풀이 · 느림"),
    ("furiosa-ai/Qwen3-30B-A3B-FP8", "Qwen3 30B A3B", "빠른 답"),
]
CHAT_MODELS = [{"id": i, "label": l, "note": n} for i, l, n in _OFFERED]
if LLM_MODEL not in [m["id"] for m in CHAT_MODELS]:
    CHAT_MODELS.insert(0, {"id": LLM_MODEL, "label": LLM_MODEL.split("/")[-1], "note": "서버에 설정된 모델"})
# S5 region questions (a dragged table / figure area) go to a vision model with the cropped image
VL_MODEL = os.environ.get("LB_VL_MODEL", "furiosa-ai/Qwen3-VL-32B-Instruct")
MAX_QUESTION_CHARS = 4000
MAX_SELECTION_CHARS = 30000
