"""카카오 응답 형식 검증 (SPEC 7-1)."""

from app.kakao import (
    MAX_LABEL_LEN,
    MAX_QUICK_REPLIES,
    callback_ack_response,
    parse_request,
    quick_replies,
    text_response,
    truncate_text,
)


def assert_valid_kakao(resp: dict) -> None:
    """4.2 규격을 지키는지 검사한다. 다른 테스트에서도 재사용한다."""
    assert resp["version"] == "2.0"
    outputs = resp["template"]["outputs"]
    assert isinstance(outputs, list) and outputs
    for out in outputs:
        text = out["simpleText"]["text"]
        assert isinstance(text, str)
        assert len(text) <= 1000
    qrs = resp["template"].get("quickReplies", [])
    assert len(qrs) <= MAX_QUICK_REPLIES
    for qr in qrs:
        assert len(qr["label"]) <= MAX_LABEL_LEN
        assert qr["action"] == "message"
        assert qr["messageText"]


def test_text_response_structure():
    resp = text_response("안녕하세요", ["받는 사람 바꾸기", "상황 바꾸기", "도움말"])
    assert_valid_kakao(resp)
    assert resp["template"]["outputs"][0]["simpleText"]["text"] == "안녕하세요"
    assert [q["label"] for q in resp["template"]["quickReplies"]] == [
        "받는 사람 바꾸기",
        "상황 바꾸기",
        "도움말",
    ]


def test_text_response_without_buttons_has_no_quick_replies():
    resp = text_response("hi")
    assert_valid_kakao(resp)
    assert "quickReplies" not in resp["template"]


def test_long_text_is_truncated_to_1000():
    resp = text_response("가" * 1500)
    text = resp["template"]["outputs"][0]["simpleText"]["text"]
    assert len(text) == 1000
    assert text.endswith("…")
    assert text[:999] == "가" * 999


def test_truncate_keeps_short_text():
    assert truncate_text("가" * 1000) == "가" * 1000


def test_quick_replies_capped_at_10_and_label_14():
    labels = [f"아주아주아주아주아주긴버튼라벨{i}" for i in range(15)]
    qrs = quick_replies(labels)
    assert len(qrs) == 10
    assert all(len(q["label"]) <= 14 for q in qrs)
    # 눌렀을 때 보내는 문장은 원래 라벨 그대로
    assert qrs[0]["messageText"] == labels[0]


def test_callback_ack_response():
    resp = callback_ack_response("잠시만요")
    assert resp == {"version": "2.0", "useCallback": True, "data": {"text": "잠시만요"}}


def test_parse_full_request():
    req = parse_request(
        {
            "userRequest": {
                "utterance": "  안녕  ",
                "user": {"id": "abc"},
                "callbackUrl": "https://example.com/cb",
            }
        }
    )
    assert req.utterance == "안녕"
    assert req.user_id == "abc"
    assert req.callback_url == "https://example.com/cb"


def test_parse_broken_requests_do_not_raise():
    for body in [{}, None, [], "x", {"userRequest": None}, {"userRequest": {"user": "x"}}]:
        req = parse_request(body)
        assert req.utterance == ""
        assert req.user_id
        assert req.callback_url is None


def test_button_pair_shows_label_and_sends_message():
    resp = text_response("누구에게?", [("교수님", "대상:교수님"), "사용법"])
    assert_valid_kakao(resp)
    qrs = resp["template"]["quickReplies"]
    assert qrs[0] == {"label": "교수님", "action": "message", "messageText": "대상:교수님"}
    assert qrs[1]["messageText"] == "사용법"


def test_split_result_into_copyable_bubbles():
    from app.kakao import split_result

    text = (
        "🎯 받는 사람: 교수님  |  📌 상황: 일반\n\n"
        "✅ 추천\n교수님, 안녕하세요.\n둘째 줄입니다.\n\n"
        "🌿 조금 더 부드럽게\n교수님, 안녕하세요!\n\n"
        "💡 한 줄 팁\n이름을 꼭 밝히세요."
    )
    parts = split_result(text)
    assert len(parts) == 3
    assert parts[0].startswith("🎯 받는 사람: 교수님")
    assert "💡 이름을 꼭 밝히세요." in parts[0]
    assert parts[1] == "교수님, 안녕하세요.\n둘째 줄입니다."
    assert parts[2] == "교수님, 안녕하세요!"


def test_split_result_without_soft_version():
    from app.kakao import split_result

    parts = split_result("✅ 추천\n문장 하나\n\n💡 한 줄 팁\n팁")
    assert parts[1:] == ["문장 하나"]


def test_split_result_falls_back_to_single_bubble():
    from app.kakao import split_result

    assert split_result("앗, 오류가 났어요") == ["앗, 오류가 났어요"]


def test_result_response_has_at_most_3_bubbles():
    from app.kakao import result_response

    long_rec = "가" * 1500
    resp = result_response(f"✅ 추천\n{long_rec}\n\n🌿 조금 더 부드럽게\n나\n\n💡 한 줄 팁\n다")
    assert_valid_kakao(resp)
    assert len(resp["template"]["outputs"]) == 3
