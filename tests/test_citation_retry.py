import asyncio

import pytest

from lb import document, generate, intent


QUESTION = "상자는 몇 개야?"
PASSAGE = {"doc_id": "doc", "rerank": 0.5,
           "chunk": {"id": 1, "page": 3, "text": "사과가 든 상자는 6개다.", "rects": []}}


def test_repair_uses_original_passages_and_verifies_initial_facts_answer(monkeypatch, llm):
    replies = iter(["facts", "6상자입니다.", "6상자입니다 [1].", "YES"])
    llm.reply = lambda _: next(replies)

    async def recover(*args, **kwargs):
        raise AssertionError("verified citation repair must not repeat retrieval")

    monkeypatch.setattr(document.evidence, "recover", recover)
    emitted = []

    async def token(text):
        emitted.append(text)

    result = asyncio.run(document.answer(["doc"], QUESTION, passages=[PASSAGE], on_token=token))
    assert result["text"] == "6상자입니다 [1]."
    assert result["citations"][0]["page"] == 3
    assert emitted == [result["text"]]
    original = llm.calls[1]["messages"][-1]["content"]
    repaired = llm.calls[2]["messages"][-1]["content"]
    assert repaired.startswith(original + "\n\n[인용 보완 요청]")
    assert repaired.endswith("[미검증 초안]\n6상자입니다.")
    assert llm.calls[3]["messages"][0]["content"] == document._VERIFY
    assert "무관한 인용이 하나라도 있으면 NO" in llm.calls[3]["messages"][-1]["content"]
    assert len(llm.calls) == 4


@pytest.mark.parametrize("draft,finish,candidates", [
    ("미확인", "stop", [PASSAGE]),
    ("6상자", "length", [PASSAGE]),
    ("6상자", "content_filter", [PASSAGE]),
    ("[99]", "stop", [PASSAGE]),
    ("6상자", "stop", []),
])
def test_repair_skips_abstained_truncated_filtered_or_empty_drafts(monkeypatch, llm, draft, finish, candidates):
    async def recover(*args, **kwargs):
        return []

    monkeypatch.setattr(document.evidence, "recover", recover)

    def reply(messages):
        if messages[0]["content"] == intent.SYSTEM:
            return "facts"
        assert "[인용 보완 요청]" not in messages[-1]["content"]
        llm.finish_reason = finish
        return draft

    llm.reply = reply
    result = asyncio.run(document.answer(["doc"], QUESTION, passages=candidates))
    assert result["abstained"] and result["text"] == generate.ABSTAIN
    assert len(llm.calls) == (2 if candidates else 1)


@pytest.mark.parametrize("repair_reply,verification", [
    ("화성의 압력은 600 Pa [1].", "NO"),
    ("6상자입니다 [1][99].", None),
    ("6상자입니다.", None),
    ("[1]", None),
])
def test_failed_repair_is_not_released_and_attempted_at_most_once(monkeypatch, llm, repair_reply, verification):
    async def recover(*args, **kwargs):
        return [PASSAGE]

    monkeypatch.setattr(document.evidence, "recover", recover)
    replies = iter(["facts", "화성의 압력은 600 Pa.", repair_reply,
                    *([verification] if verification is not None else []), "화성의 압력은 600 Pa."])
    llm.reply = lambda _: next(replies)
    emitted = []

    async def token(text):
        emitted.append(text)

    result = asyncio.run(document.answer(["doc"], "화성의 압력은?", passages=[PASSAGE], on_token=token))
    assert result["abstained"] and not result["citations"] and not emitted
    assert sum("[인용 보완 요청]" in call["messages"][-1]["content"] for call in llm.calls) == 1


@pytest.mark.parametrize("filtered_turn", [3, 4])
def test_repaired_answer_requires_complete_repair_and_verification(monkeypatch, llm, filtered_turn):
    async def recover(*args, **kwargs):
        return []

    monkeypatch.setattr(document.evidence, "recover", recover)
    replies = iter(["facts", "6상자입니다.", "6상자입니다 [1].", "YES"])

    def reply(_):
        if len(llm.calls) == filtered_turn:
            llm.finish_reason = "content_filter"
        return next(replies)

    llm.reply = reply
    result = asyncio.run(document.answer(["doc"], QUESTION, passages=[PASSAGE]))
    assert result["abstained"] and not result["citations"]
    assert len(llm.calls) == filtered_turn
