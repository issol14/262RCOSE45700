import asyncio

import pytest

from lb import document, generate, intent, pipeline


def _passage(number, text, score=0.5):
    return {"doc_id": "doc", "rerank": score,
            "chunk": {"id": number, "page": number, "text": text, "rects": []}}


def _wider_search(monkeypatch, initial, recovered, wider, query):
    calls = []

    async def recover(ids, question, passages, **kwargs):
        assert ids == ["doc"] and question == query and passages == initial
        calls.append("recover")
        return recovered

    def retrieve_many(ids, queries, rerank_query, *, top_k):
        assert ids == ["doc"] and queries == [query] and rerank_query == query and top_k == 12
        calls.append("widen")
        return wider

    monkeypatch.setattr(document.evidence, "recover", recover)
    monkeypatch.setattr(document.retrieve, "retrieve_many", retrieve_many)
    return calls


def test_expansion_uses_original_question_and_cites_new_evidence(monkeypatch, llm):
    first = _passage(1, "사업비 일반 규정")
    neighbor = _passage(2, "사업비 집행 주체")
    additional = _passage(7, "2024년 교부금은 30억원 늘었다.", 0.3)
    query = "2024년 교부금이 얼마나 늘었나요?"
    calls = _wider_search(monkeypatch, [first], [first, neighbor], [first, additional], query)

    def reply(messages):
        system = messages[0]["content"]
        if system == intent.SYSTEM:
            return "facts"
        if system == document._VERIFY:
            assert "[2] 2024년 교부금" in messages[-1]["content"]
            return "YES"
        return "30억원 늘었어요 [2]." if "2024년 교부금은 30억원 늘었다." in messages[-1]["content"] else "미확인"

    llm.reply = reply
    emitted = []

    async def token(value):
        emitted.append(value)

    result = asyncio.run(pipeline.answer(["doc"], "얼마나 늘었나요?", standalone=query,
                                         passages=[first], on_token=token))
    assert calls == ["recover", "widen"]
    assert not result["abstained"]
    assert [cite["page"] for cite in result["citations"]] == [7]
    assert emitted == ["30억원 늘었어요 [2]."]


@pytest.mark.parametrize("additional_score", [None, 0.001])
def test_expansion_has_no_draft_without_new_candidate_above_floor(monkeypatch, llm, additional_score):
    first = _passage(1, "사업비 일반 규정")
    neighbor = _passage(2, "사업비 집행 주체")
    widened = [first, neighbor]
    if additional_score is not None:
        widened.append(_passage(7, "관련 없는 폐지 규정", additional_score))
    query = "2024년 교부금이 얼마나 늘었나요?"
    calls = _wider_search(monkeypatch, [first], [first, neighbor], widened, query)
    replies = iter(["facts", "미확인", "미확인"])
    llm.reply = lambda _: next(replies)

    result = asyncio.run(pipeline.answer(["doc"], query, passages=[first], tau=0.01))
    assert calls == ["recover", "widen"]
    assert result["text"] == generate.ABSTAIN
    assert len(llm.calls) == 3


@pytest.mark.parametrize("citation", [1, 2])
def test_expansion_draft_requires_new_citation_and_semantic_approval(monkeypatch, llm, citation):
    first = _passage(1, "사업비 일반 규정")
    additional = _passage(7, "2023년 교부금은 30억원 늘었다.", 0.3)
    query = "2024년 교부금이 얼마나 늘었나요?"
    calls = _wider_search(monkeypatch, [first], [first], [first, additional], query)
    replies = iter(["facts", "미확인", "미확인", f"2024년에 30억원 늘었어요 [{citation}].", "NO"])
    llm.reply = lambda _: next(replies)
    emitted = []

    async def token(value):
        emitted.append(value)

    result = asyncio.run(pipeline.answer(["doc"], query, passages=[first], on_token=token))
    assert calls == ["recover", "widen"]
    assert result["abstained"] and not result["citations"] and not emitted
    assert len(llm.calls) == (4 if citation == 1 else 5)


@pytest.mark.parametrize("kwargs", [{"selection": {"text": "인용한 문단"}}, {"chat_quote": "대화 인용"}])
def test_expansion_does_not_widen_explicitly_selected_context(monkeypatch, llm, kwargs):
    first = _passage(1, "사업비 일반 규정")

    async def recover(*args, **ignored):
        return [first]

    def unexpected_search(*args, **ignored):
        pytest.fail("explicitly selected context should skip wider search")

    monkeypatch.setattr(document.evidence, "recover", recover)
    monkeypatch.setattr(document.retrieve, "retrieve_many", unexpected_search)
    llm.reply = lambda messages: "facts" if messages[0]["content"] == intent.SYSTEM else "미확인"

    result = asyncio.run(pipeline.answer(["doc"], "교부금은?", passages=[first], **kwargs))
    assert result["abstained"]
