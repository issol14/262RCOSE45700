import asyncio

from lb import document, generate, intent, pipeline, summarize


def _passage(score=0.5):
    return {"doc_id": "doc", "rerank": score,
            "chunk": {"id": 0, "page": 3, "text": "상자마다 사과가 8개이고, 상자는 6개다.", "rects": []}}


def test_full_summary_skips_relevance_search(monkeypatch, llm):
    llm.reply = "summary"

    async def summary(ids, question, **kwargs):
        assert ids == ["doc"] and question == "문서내용을 요약해줘"
        return {"text": "문서 핵심 [1]", "abstained": False}

    monkeypatch.setattr(summarize, "summarize", summary)
    monkeypatch.setattr(document.retrieve, "retrieve_many", lambda *args: (_ for _ in ()).throw(
        AssertionError("whole document summary must not depend on ranked results")))
    events = []

    async def progress(*args):
        events.append(args)

    result = asyncio.run(pipeline.answer(["doc"], "문서내용을 요약해줘", on_step=progress))
    assert result["text"] == "문서 핵심 [1]"
    assert events == [("read", "첨부 문서를 읽고 답변을 준비하고 있어요.", None, False)]


def test_inference_uses_premises_even_for_a_question_with_no_calculation_keyword(llm):
    def reply(messages):
        system = messages[0]["content"]
        if system == intent.SYSTEM:
            return "inference"
        if system == document._VERIFY:
            return "YES"
        assert system == document._INFERENCE
        return "한 상자에 8개씩 6상자 [1]라서 총 48개예요."

    llm.reply = reply
    answer = asyncio.run(pipeline.answer(["doc"], "그래서 사과는 모두 몇 개야?", passages=[_passage()]))
    assert not answer["abstained"] and "48" in answer["text"]
    assert answer["citations"][0]["page"] == 3


def test_weak_search_uses_recovered_passages_and_checks_answer(monkeypatch, llm):
    seen = []

    async def recover(ids, question, passages, **kwargs):
        seen.append((ids, question, passages))
        return [_passage(0.002)]

    monkeypatch.setattr(document.evidence, "recover", recover)

    def reply(messages):
        system = messages[0]["content"]
        if system == intent.SYSTEM:
            return "inference"
        if system == document._VERIFY:
            assert "[1] 상자마다" in messages[-1]["content"]
            return "YES"
        return "조건 [1]으로 계산하면 48개입니다."

    llm.reply = reply
    result = asyncio.run(pipeline.answer(["doc"], "모두 몇 개야?", passages=[_passage(0)]))
    assert seen and not result["abstained"] and "48" in result["text"]


def test_recovered_draft_is_not_exposed_when_citation_is_unrelated(monkeypatch, llm):
    async def recover(*args, **kwargs):
        return [_passage(0)]

    monkeypatch.setattr(document.evidence, "recover", recover)

    def reply(messages):
        system = messages[0]["content"]
        return {intent.SYSTEM: "facts", document._VERIFY: "NO"}.get(system, "화성의 압력은 600 Pa [1].")

    llm.reply = reply
    emitted = []

    async def token(value):
        emitted.append(value)

    result = asyncio.run(pipeline.answer(["doc"], "화성의 압력은?", passages=[_passage(0)], on_token=token))
    assert result["text"] == generate.ABSTAIN and result["gate"]
    assert not emitted and not result["citations"]


def test_recovers_when_model_cannot_answer_from_high_ranked_passage(monkeypatch, llm):
    async def recover(*args, **kwargs):
        return [_passage()]

    monkeypatch.setattr(document.evidence, "recover", recover)
    replies = iter(["facts", "미확인", "6상자예요 [1].", "YES"])
    llm.reply = lambda _: next(replies)

    result = asyncio.run(pipeline.answer(["doc"], "상자는 몇 개야?", passages=[_passage()]))
    assert result["text"] == "6상자예요 [1]."
    assert not result["gate"]


def test_rewrites_paper_answer_when_outside_background_dominate(monkeypatch, llm):
    passage = _passage()
    passage["chunk"]["text"] = "이 논문은 한 기관의 데이터만 사용해 모델 성능을 평가했다."
    calls = iter([
        "inference",
        "다기관 데이터가 가장 중요합니다. 이 논문도 여러 국가에서 일반화했습니다 [1].",
        "NO",
        "논문은 한 기관에서만 평가했습니다 [1]. 다른 기관에도 같은 성능이 나오는지는 이 결과로 판단하기 어렵습니다. "
        "참고 배경으로, 일반적으로 기관 간 외부 검증은 이런 한계를 살피는 방법입니다.",
        "YES",
    ])
    llm.reply = lambda _: next(calls)

    async def recover(*args, **kwargs):
        return [passage]

    monkeypatch.setattr(document.evidence, "recover", recover)
    visible = []

    async def token(text):
        visible.append(text)

    result = asyncio.run(pipeline.answer(
        ["doc"], "이 논문 결과를 다른 기관에도 적용할 수 있을까?", passages=[passage], on_token=token,
    ))
    assert not result["abstained"]
    assert visible == [result["text"]]
    assert "한 기관에서만 평가했습니다 [1]" in result["text"]
    assert "참고 배경" in result["text"] and "여러 국가" not in result["text"]


def _screen():
    seen = {"draft": [], "token": [], "discard": 0, "steps": []}

    async def draft(text):
        seen["draft"].append(text)

    async def token(text):
        seen["token"].append(text)

    async def discard():
        seen["discard"] += 1

    async def step(key, label, detail, done):
        seen["steps"].append(key)
    return seen, {"on_draft": draft, "on_token": token, "on_discard": discard, "on_step": step}


def test_a_facts_draft_is_shown_while_it_is_written(llm):
    llm.reply = lambda messages: "facts" if messages[0]["content"] == intent.SYSTEM else "상자는 6개예요 [1]."
    seen, screen = _screen()
    result = asyncio.run(pipeline.answer(["doc"], "상자는 몇 개야?", passages=[_passage()], **screen))
    assert result["text"] == "상자는 6개예요 [1]."
    assert len(seen["draft"]) == 2 and "".join(seen["draft"]) == result["text"]   # piece by piece, as it comes
    assert seen["token"] == [] and seen["discard"] == 0   # already on screen, so not sent again


def test_a_facts_draft_without_a_citation_is_taken_back(monkeypatch, llm):
    async def recover(*args, **kwargs):
        return [_passage()]

    monkeypatch.setattr(document.evidence, "recover", recover)
    replies = iter(["facts", "상자는 6개예요.", "상자는 6개예요 [1].", "YES"])
    llm.reply = lambda _: next(replies)
    seen, screen = _screen()
    result = asyncio.run(pipeline.answer(["doc"], "상자는 몇 개야?", passages=[_passage()], **screen))
    assert result["text"] == "상자는 6개예요 [1]."
    assert "".join(seen["draft"]) == "상자는 6개예요." and seen["discard"] == 1
    assert seen["token"] == [result["text"]]   # the recovered draft is shown only after it is verified
    assert seen["steps"] == ["read", "recover", "verify"]


def test_an_inference_draft_is_shown_only_after_it_is_verified(llm):
    def reply(messages):
        system = messages[0]["content"]
        if system == intent.SYSTEM:
            return "inference"
        if system == document._VERIFY:
            return "YES"
        return "한 상자에 8개씩 6상자 [1]라서 총 48개예요."

    llm.reply = reply
    seen, screen = _screen()
    result = asyncio.run(pipeline.answer(["doc"], "사과는 모두 몇 개야?", passages=[_passage()], **screen))
    assert seen["draft"] == [] and seen["token"] == [result["text"]]
    assert seen["steps"] == ["read", "write", "verify"]   # what is being done meanwhile
