import asyncio
import json

import pytest

from lb import intent


@pytest.mark.parametrize(("reply", "expected"), [
    ("summary", intent.SUMMARY),
    ("```json\n{\"intent\": \"INFERENCE\"}\n```", intent.INFERENCE),
    ('"facts"', intent.FACTS),
    ("summary or inference", intent.FACTS),
    ("{\"intent\": [\"summary\"]}", intent.FACTS),
    ("", intent.FACTS),
])
def test_parse_only_accepts_known_route_labels(reply, expected):
    assert intent.parse(reply) == expected


def test_classifier_receives_question_and_selection_as_data(llm):
    llm.reply = "inference"
    question = "이 배경에서 조건을 반대로 적용하면 어떤 변화가 생길까?"
    quote = "모든 값을 2배로 기록했다."
    assert asyncio.run(intent.classify(question, model="test-model", quote=quote)) == intent.INFERENCE
    call, = llm.calls
    assert call["model"] == "test-model"
    assert call["messages"][0] == {"role": "system", "content": intent.SYSTEM}
    assert json.loads(call["messages"][1]["content"]) == {"question": question, "quoted_context": quote}


def test_classifier_falls_back_when_generation_was_cut_off(llm):
    llm.reply = "summary"
    llm.finish_reason = "length"
    assert asyncio.run(intent.classify("자료의 핵심이 뭐야?")) == intent.FACTS
