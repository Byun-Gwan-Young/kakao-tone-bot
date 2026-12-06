"""라우팅 검증 (SPEC 7-2, 7-4) + 처음 설정 대화 흐름."""

import asyncio

import pytest

from app.prompts import SITUATIONS, TARGETS
from app.router import (
    AUTO_READY_TEXT,
    HELP_QR,
    READY_QR,
    RESULT_QR,
    WELCOME_TEXT,
    CorrectionRequest,
    Reply,
    route,
    target_buttons,
)
from app.state import STEP_ASK_SITUATION, STEP_ASK_TARGET, UserState
from tests.test_kakao_format import assert_valid_kakao


def _text(reply: Reply) -> str:
    return reply.response["template"]["outputs"][0]["simpleText"]["text"]


def _labels(reply: Reply) -> list[str]:
    return [q["label"] for q in reply.response["template"].get("quickReplies", [])]


def _messages(reply: Reply) -> list[str]:
    return [q["messageText"] for q in reply.response["template"].get("quickReplies", [])]


def _ready() -> UserState:
    """처음 설정을 마친 사용자."""
    return UserState(setup_done=True)


# ---------------------------------------------------------------- 처음 들어왔을 때
@pytest.mark.parametrize("utt", ["", "시작", "처음", "처음부터", "  시작  "])
def test_start_asks_target_first(utt):
    st = UserState()
    reply = route(utt, st)
    assert isinstance(reply, Reply)
    assert_valid_kakao(reply.response)
    assert _text(reply) == WELCOME_TEXT
    assert "처음부터" in _text(reply)
    assert "알아서(바로 쓰기)" in _labels(reply)
    assert _labels(reply) == [label for label, _ in target_buttons()]
    assert _messages(reply) == [f"대상:{t}" for t in TARGETS]
    assert st.step == STEP_ASK_TARGET


def test_onboarding_target_then_situation_then_ready():
    st = UserState()
    route("", st)

    reply = route("대상:교수님", st)
    assert isinstance(reply, Reply)
    assert st.target == "교수님"
    assert st.step == STEP_ASK_SITUATION
    assert "어떤 상황인가요?" in _text(reply)
    assert _messages(reply) == [f"상황:{s}" for s in SITUATIONS]
    assert _labels(reply)[0] == "일반(그냥 다듬기)"
    assert_valid_kakao(reply.response)

    reply = route("상황:결석·지각·연차", st)
    assert isinstance(reply, Reply)
    assert st.step is None and st.setup_done
    assert "받는 사람: 교수님" in _text(reply)
    assert "보낼 말" in _text(reply)
    assert "처음부터" in _text(reply)
    assert _labels(reply) == READY_QR


def test_auto_target_skips_situation_and_waits_for_sentence():
    st = UserState()
    route("", st)
    reply = route("대상:알아서", st)
    assert isinstance(reply, Reply)
    assert st.setup_done and st.step is None
    assert st.target == "알아서" and st.situation == "일반"
    assert AUTO_READY_TEXT in _text(reply)
    assert "문장 보고 알아서" in _text(reply)

    result = route("팀장님 내일 반차 쓸게요", st)
    assert result == CorrectionRequest(
        text="팀장님 내일 반차 쓸게요", target="알아서", situation="일반"
    )


def test_auto_target_corrects_kept_draft_immediately():
    st = UserState()
    route("내일 반차 쓸게요", st)
    result = route("대상:알아서", st)
    assert result == CorrectionRequest(text="내일 반차 쓸게요", target="알아서", situation="일반")


def test_auto_target_after_setup_only_changes_target():
    st = UserState(setup_done=True, situation="감사")
    reply = route("대상:알아서", st)
    assert isinstance(reply, Reply)
    assert st.target == "알아서" and st.situation == "감사"


def test_sentence_before_setup_is_kept_then_corrected():
    st = UserState()
    reply = route("내일 몸살나서 못가요", st)
    assert isinstance(reply, Reply)
    assert "누구에게" in _text(reply)
    assert st.draft == "내일 몸살나서 못가요"

    route("대상:교수님", st)
    result = route("상황:결석·지각·연차", st)
    assert result == CorrectionRequest(
        text="내일 몸살나서 못가요", target="교수님", situation="결석·지각·연차"
    )
    assert st.draft is None
    assert st.last_text == "내일 몸살나서 못가요"


def test_sentence_while_asking_situation_is_kept():
    st = UserState()
    route("", st)
    route("대상:선배", st)
    reply = route("어제 밥 사주셔서 감사해요", st)
    assert isinstance(reply, Reply)
    assert "받아 뒀어요" in _text(reply)
    assert st.step == STEP_ASK_SITUATION
    result = route("상황:감사", st)
    assert result == CorrectionRequest(
        text="어제 밥 사주셔서 감사해요", target="선배", situation="감사"
    )


def test_inline_spec_skips_onboarding():
    st = UserState()
    result = route("교수님/결석: 내일 못가요", st)
    assert result == CorrectionRequest(
        text="내일 못가요", target="교수님", situation="결석·지각·연차"
    )
    assert st.setup_done


# ---------------------------------------------------------------- 사용법·설정 변경
@pytest.mark.parametrize("utt", ["도움말", "사용법"])
def test_help(utt):
    reply = route(utt, UserState())
    assert isinstance(reply, Reply)
    assert_valid_kakao(reply.response)
    assert "현재 설정" in _text(reply)
    assert "받는 사람: 상사" in _text(reply)
    assert _labels(reply) == HELP_QR


def test_change_target_buttons():
    reply = route("받는 사람 바꾸기", _ready())
    assert isinstance(reply, Reply)
    assert_valid_kakao(reply.response)
    assert "누구에게" in _text(reply)
    assert _messages(reply) == [f"대상:{t}" for t in TARGETS]


def test_change_situation_buttons():
    reply = route("상황 바꾸기", _ready())
    assert isinstance(reply, Reply)
    assert_valid_kakao(reply.response)
    assert "어떤 상황" in _text(reply)
    assert _messages(reply) == [f"상황:{s}" for s in SITUATIONS]


def test_set_target_after_setup():
    st = _ready()
    reply = route("대상:교수님", st)
    assert isinstance(reply, Reply)
    assert st.target == "교수님"
    assert "받는 사람을 바꿨어요" in _text(reply)
    assert "받는 사람: 교수님" in _text(reply)
    assert _labels(reply) == READY_QR


def test_set_situation_after_setup():
    st = _ready()
    reply = route("상황:조의(부고)", st)
    assert isinstance(reply, Reply)
    assert st.situation == "조의(부고)"
    assert "상황: 조의(부고)" in _text(reply)


def test_change_after_result_offers_redo():
    st = UserState(setup_done=True, last_text="내일 못가요")
    reply = route("대상:교수님", st)
    assert isinstance(reply, Reply)
    assert "다시 다듬기" in _text(reply)
    assert _labels(reply)[0] == "다시 다듬기"


def test_redo_uses_last_text_with_current_settings():
    st = UserState(setup_done=True, last_text="내일 못가요", target="교수님")
    assert route("다시 다듬기", st) == CorrectionRequest(
        text="내일 못가요", target="교수님", situation="일반"
    )


def test_redo_without_text():
    reply = route("다시 다듬기", _ready())
    assert isinstance(reply, Reply)
    assert "다시 다듬을 문장이 없어요" in _text(reply)


def test_unknown_target_is_corrected():
    st = _ready()
    result = route("대상:외계인", st)
    assert isinstance(result, CorrectionRequest)
    assert result.text == "대상:외계인"
    assert st.target == "상사"


def test_plain_sentence_is_corrected_with_current_settings():
    st = UserState(target="선배", situation="감사", setup_done=True)
    result = route("어제 밥 사주셔서 감사", st)
    assert result == CorrectionRequest(
        text="어제 밥 사주셔서 감사", target="선배", situation="감사"
    )


# ---------------------------------------------------------------- 결과 보기
def test_result_without_any_result():
    reply = route("결과 보기", _ready())
    assert isinstance(reply, Reply)
    assert "아직 다듬은 문장이 없어요" in _text(reply)


def test_result_shows_last_result_split():
    st = UserState(
        setup_done=True,
        last_result=(
            "🎯 머리말\n\n✅ 추천\n좋은 문장\n\n"
            "🌿 조금 더 부드럽게\n부드러운 문장\n\n💡 한 줄 팁\n팁"
        ),
    )
    reply = route("결과 보기", st)
    assert isinstance(reply, Reply)
    texts = [o["simpleText"]["text"] for o in reply.response["template"]["outputs"]]
    assert texts[1:] == ["좋은 문장", "부드러운 문장"]
    assert _labels(reply) == RESULT_QR


async def test_result_while_pending():
    st = _ready()
    st.pending = asyncio.create_task(asyncio.sleep(1))
    try:
        reply = route("결과 보기", st)
        assert isinstance(reply, Reply)
        assert "아직 다듬는 중" in _text(reply)
        assert _labels(reply) == ["결과 보기"]
    finally:
        st.pending.cancel()


# ---------------------------------------------------------------- 한 줄 지정
def test_safety_rule_resets_situation_when_only_target_given():
    """조의 설정 후 받는 사람만 지정하면 상황이 일반으로 초기화된다 (SPEC 7-4)."""
    st = _ready()
    route("상황:조의(부고)", st)
    assert st.situation == "조의(부고)"

    result = route("거래처: 견적서 언제 와요", st)
    assert isinstance(result, CorrectionRequest)
    assert st.target == "거래처·고객"
    assert st.situation == "일반"
    assert result == CorrectionRequest(
        text="견적서 언제 와요", target="거래처·고객", situation="일반"
    )


def test_situation_only_keeps_target():
    st = UserState(target="교수님", setup_done=True)
    result = route("감사: 추천서 써주셔서 감사해요", st)
    assert isinstance(result, CorrectionRequest)
    assert st.target == "교수님"
    assert st.situation == "감사"


def test_inline_settings_persist():
    st = UserState()
    route("교수님/결석: 내일 못가요", st)
    result = route("과제 늦게 내도 될까요", st)
    assert result == CorrectionRequest(
        text="과제 늦게 내도 될까요", target="교수님", situation="결석·지각·연차"
    )
