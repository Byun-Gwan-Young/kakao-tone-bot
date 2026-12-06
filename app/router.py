"""사용자 발화 → 안내 / 설정 / 교정 분기.

`route()`는 즉시 보낼 응답(`Reply`) 또는 교정 요청(`CorrectionRequest`)을 돌려준다.
실제 교정(LLM 호출)과 5초 제한 처리는 `app.main`이 맡는다.

대화 흐름
  1) 처음 들어오면(웰컴 블록, '시작') 챗봇이 먼저 "누구에게 보낼까요?"를 묻는다.
  2) 받는 사람을 고르면 "어떤 상황인가요?"를 이어서 묻는다.
  3) 다 고르면 "이제 보낼 말을 보내 주세요"로 안내한다.
  - 설정 전에 문장부터 보내면 문장을 받아 두고 1~2를 물은 뒤 바로 다듬는다.
  - 설정을 마친 뒤에는 문장을 보내면 곧바로 다듬는다.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.kakao import Button, result_response, text_response
from app.prompts import AUTO_TARGET, DEFAULT_SITUATION, SITUATIONS, TARGETS, settings_line
from app.state import STEP_ASK_SITUATION, STEP_ASK_TARGET, UserState

CMD_START = "처음부터"
CMD_CHANGE_TARGET = "받는 사람 바꾸기"
CMD_CHANGE_SITUATION = "상황 바꾸기"
CMD_HELP = "사용법"
CMD_REDO = "다시 다듬기"
CMD_RESULT = "결과 보기"
START_COMMANDS = {"", CMD_START, "시작", "처음"}
HELP_COMMANDS = {CMD_HELP, "도움말"}

TARGET_PREFIX = "대상:"
SITUATION_PREFIX = "상황:"

# 결과 아래 버튼
RESULT_QR: list[Button] = [CMD_REDO, CMD_CHANGE_TARGET, CMD_CHANGE_SITUATION, CMD_HELP]
# 설정을 마쳤고 문장을 기다릴 때 버튼
READY_QR: list[Button] = [CMD_CHANGE_TARGET, CMD_CHANGE_SITUATION, CMD_HELP]
# 동기 모드에서 시간이 넘었을 때 버튼
WAIT_QR: list[Button] = [CMD_RESULT]
HELP_QR: list[Button] = [CMD_START, CMD_CHANGE_TARGET, CMD_CHANGE_SITUATION]

INLINE_HEAD_MAX = 20

# 버튼에서 라벨만 보고 뜻이 헷갈리는 것은 화면 라벨을 따로 둔다.
TARGET_BUTTON_LABELS = {AUTO_TARGET: "알아서(바로 쓰기)"}
SITUATION_BUTTON_LABELS = {"일반": "일반(그냥 다듬기)"}

RESTART_HINT = "다시 고르고 싶으면 언제든 '처음부터'라고 보내 주세요."
AUTO_HINT = "고르기 번거로우면 '알아서(바로 쓰기)'를 누르고 바로 문장을 보내셔도 돼요."

WELCOME_TEXT = (
    "안녕하세요! 말투교정기예요 ✍️\n"
    "대충 쓴 말을 받는 사람과 상황에 맞게, 바로 보낼 수 있는 문장으로 다듬어 드려요.\n\n"
    "먼저, 누구에게 보낼 메시지인가요?\n"
    f"{AUTO_HINT}\n\n"
    f"※ {RESTART_HINT}"
)
DRAFT_ASK_TARGET_TEXT = (
    "좋아요, 이 문장을 다듬어 드릴게요 ✍️\n"
    "누구에게 보낼 메시지인가요?\n"
    "(잘 모르겠으면 '알아서(바로 쓰기)'를 누르세요)"
)
ASK_TARGET_TEXT = "누구에게 보낼 메시지인가요?"
ASK_SITUATION_TEXT = "어떤 상황인가요?"
READY_TEXT = (
    "준비 끝! 이제 보낼 말을 편하게 막 써서 보내 주세요.\n"
    "알아서 다듬어 드릴게요 ✍️\n\n"
    f"{RESTART_HINT}"
)
AUTO_READY_TEXT = (
    "좋아요! 받는 사람과 상황은 문장을 보고 알아서 맞출게요.\n"
    "이제 보낼 말을 편하게 막 써서 보내 주세요 ✍️\n\n"
    "특정 대상에 맞추고 싶으면 언제든 '처음부터'라고 보내 주세요."
)
NEXT_TEXT_HINT = "이제 보낼 말을 보내 주세요."
REDO_HINT = "방금 문장에 바로 적용하려면 '다시 다듬기'를 눌러 주세요."

HELP_TEXT = """✍️ 말투교정기 사용법

• 보낼 말을 편하게 막 써서 보내면, 정해 둔 받는 사람·상황에 맞게 다듬어 드려요.
• 결과는 말풍선으로 나눠서 와요. 문장 말풍선을 길게 눌러 그대로 복사하세요.
• 아래 버튼으로 받는 사람·상황을 언제든 바꿀 수 있어요.
• '다시 다듬기'를 누르면 방금 문장을 다른 버전으로 다시 다듬어요.
• 받는 사람을 '알아서'로 두면 고르지 않아도 문장을 보고 알아서 맞춰요.
• 처음부터 다시 고르려면 '처음부터'라고 보내세요.

한 줄로 지정할 수도 있어요.
예) 교수님/결석: 내일 몸살나서 수업 못갈거같아요
예) 거래처: 견적서 언제 와요"""

PENDING_TEXT = "아직 다듬는 중이에요… 잠시 후 '결과 보기'를 다시 눌러 주세요."
NO_RESULT_TEXT = "아직 다듬은 문장이 없어요. 고칠 문장을 보내 주세요."
NO_TEXT_TEXT = "다시 다듬을 문장이 없어요. 고칠 문장을 보내 주세요."


@dataclass(frozen=True)
class Reply:
    """바로 보낼 카카오 응답."""

    response: dict


@dataclass(frozen=True)
class CorrectionRequest:
    """교정할 문장과 적용할 설정."""

    text: str
    target: str
    situation: str


@dataclass(frozen=True)
class InlineSpec:
    target: str | None
    situation: str | None
    body: str


# ---------------------------------------------------------------- 한 줄 지정 파싱
def _label_head(label: str) -> str:
    """라벨에서 `·`, `(` 앞부분. 예: `조의(부고)` → `조의`, `거래처·고객` → `거래처`."""
    for sep in ("·", "("):
        label = label.split(sep, 1)[0]
    return label


def match_label(part: str, labels) -> str | None:
    """part와 일치하는 라벨을 찾는다. 같음 > 앞부분 같음 > 포함 순으로 우선한다."""
    part = "".join(part.split())
    if not part:
        return None
    labels = list(labels)
    for label in labels:
        if part == label:
            return label
    for label in labels:
        if part == _label_head(label):
            return label
    for label in labels:
        if part in label:
            return label
    return None


def parse_inline(utterance: str) -> InlineSpec | None:
    """`<머리>:<본문>` 형식이면 InlineSpec, 아니면 None."""
    if ":" not in utterance:
        return None
    head, body = utterance.split(":", 1)
    head, body = head.strip(), body.strip()
    if not head or len(head) > INLINE_HEAD_MAX or not body:
        return None

    target = situation = None
    for part in head.split("/"):
        if target is None and (found := match_label(part, TARGETS)):
            target = found
        elif situation is None and (found := match_label(part, SITUATIONS)):
            situation = found
    if target is None and situation is None:
        return None
    return InlineSpec(target=target, situation=situation, body=body)


# ---------------------------------------------------------------- 응답 조각
def target_buttons() -> list[Button]:
    """화면에는 '교수님'만 보이고, 누르면 '대상:교수님'이 전송된다."""
    return [
        (TARGET_BUTTON_LABELS.get(label, label), f"{TARGET_PREFIX}{label}") for label in TARGETS
    ]


def situation_buttons() -> list[Button]:
    return [
        (SITUATION_BUTTON_LABELS.get(label, label), f"{SITUATION_PREFIX}{label}")
        for label in SITUATIONS
    ]


def _current(state: UserState) -> str:
    return settings_line(state.target, state.situation)


def _ask_target(state: UserState, text: str) -> Reply:
    state.step = STEP_ASK_TARGET
    return Reply(text_response(text, target_buttons()))


def _ask_situation(state: UserState, text: str) -> Reply:
    state.step = STEP_ASK_SITUATION
    return Reply(text_response(text, situation_buttons()))


def _ready_buttons(state: UserState) -> list[Button]:
    return [CMD_REDO, *READY_QR] if state.last_text else list(READY_QR)


def _changed_reply(state: UserState, what: str) -> Reply:
    """설정을 마친 뒤 받는 사람/상황 하나를 바꿨을 때."""
    hint = REDO_HINT if state.last_text else NEXT_TEXT_HINT
    text = f"{what}을 바꿨어요.\n{_current(state)}\n\n{hint}"
    return Reply(text_response(text, _ready_buttons(state)))


def help_reply(state: UserState) -> Reply:
    return Reply(text_response(f"{HELP_TEXT}\n\n현재 설정\n{_current(state)}", HELP_QR))


def _correction(state: UserState, text: str) -> CorrectionRequest:
    state.last_text = text
    return CorrectionRequest(text=text, target=state.target, situation=state.situation)


def _finish_setup(state: UserState, ready_text: str = READY_TEXT) -> Reply | CorrectionRequest:
    """처음 설정을 마쳤을 때: 받아 둔 문장이 있으면 바로 다듬는다."""
    state.step = None
    state.setup_done = True
    if state.draft:
        draft, state.draft = state.draft, None
        return _correction(state, draft)
    return Reply(text_response(f"{_current(state)}\n\n{ready_text}", list(READY_QR)))


# ---------------------------------------------------------------- 라우팅
def route(utterance: str, state: UserState) -> Reply | CorrectionRequest:
    text = utterance.strip()

    # 처음 들어옴 / 처음부터: 챗봇이 먼저 받는 사람을 묻는다.
    if text in START_COMMANDS:
        state.draft = None
        return _ask_target(state, WELCOME_TEXT)

    if text in HELP_COMMANDS:
        return help_reply(state)

    if text == CMD_CHANGE_TARGET:
        return Reply(text_response(ASK_TARGET_TEXT, target_buttons()))

    if text == CMD_CHANGE_SITUATION:
        return Reply(text_response(ASK_SITUATION_TEXT, situation_buttons()))

    if text.startswith(TARGET_PREFIX):
        label = text[len(TARGET_PREFIX) :].strip()
        if label in TARGETS:
            state.target = label
            onboarding = state.step == STEP_ASK_TARGET or not state.setup_done
            if label == AUTO_TARGET and onboarding:
                # '알아서'를 고르면 상황은 묻지 않고 바로 문장을 받는다.
                state.situation = DEFAULT_SITUATION
                return _finish_setup(state, AUTO_READY_TEXT)
            if onboarding:
                # 처음 설정 중이면 상황을 이어서 묻는다.
                return _ask_situation(state, f"받는 사람: {label} ✔️\n{ASK_SITUATION_TEXT}")
            return _changed_reply(state, "받는 사람")

    if text.startswith(SITUATION_PREFIX):
        label = text[len(SITUATION_PREFIX) :].strip()
        if label in SITUATIONS:
            state.situation = label
            if state.step is not None or not state.setup_done:
                return _finish_setup(state)
            return _changed_reply(state, "상황")

    if text == CMD_RESULT:
        if state.is_pending:
            return Reply(text_response(PENDING_TEXT, WAIT_QR))
        if state.last_result:
            return Reply(result_response(state.last_result, RESULT_QR))
        return Reply(text_response(NO_RESULT_TEXT, _ready_buttons(state)))

    if text == CMD_REDO:
        if state.last_text:
            return _correction(state, state.last_text)
        return Reply(text_response(NO_TEXT_TEXT, _ready_buttons(state)))

    # 그 외: 다듬을 문장.
    inline = parse_inline(text)
    if inline is not None:
        # 한 줄 지정이면 설정을 저장하고 본문을 바로 다듬는다.
        if inline.target is not None:
            state.target = inline.target
            if inline.situation is None:
                # 안전 규칙: 받는 사람만 지정하면 상황을 일반으로 초기화
                state.situation = DEFAULT_SITUATION
        if inline.situation is not None:
            state.situation = inline.situation
        state.step = None
        state.draft = None
        state.setup_done = True
        return _correction(state, inline.body)

    if state.step == STEP_ASK_SITUATION:
        # 상황을 묻는 중에 문장을 보냄: 문장을 받아 두고 다시 묻는다.
        state.draft = text
        return _ask_situation(state, f"문장은 받아 뒀어요 👍\n{ASK_SITUATION_TEXT}")

    if state.step == STEP_ASK_TARGET or not state.setup_done:
        # 아직 설정 전: 문장을 받아 두고 받는 사람부터 묻는다.
        state.draft = text
        return _ask_target(state, DRAFT_ASK_TARGET_TEXT)

    return _correction(state, text)
