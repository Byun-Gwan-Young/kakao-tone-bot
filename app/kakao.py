"""카카오 i 오픈빌더 스킬 요청 파싱과 응답 JSON 생성.

응답 제한: 텍스트 1000자, 말풍선 3개, quickReplies 10개, 라벨 14자.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

MAX_TEXT_LEN = 1000
MAX_QUICK_REPLIES = 10
MAX_LABEL_LEN = 14
MAX_OUTPUTS = 3  # 말풍선 최대 개수
ANONYMOUS_USER = "anonymous"


@dataclass(frozen=True)
class KakaoRequest:
    utterance: str
    user_id: str
    callback_url: str | None


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def parse_request(body: Any) -> KakaoRequest:
    """스킬 요청 본문에서 필요한 필드만 꺼낸다. 형식이 이상해도 예외를 던지지 않는다."""
    user_request = _as_dict(_as_dict(body).get("userRequest"))
    user = _as_dict(user_request.get("user"))

    utterance = user_request.get("utterance")
    utterance = utterance.strip() if isinstance(utterance, str) else ""

    user_id = user.get("id")
    user_id = str(user_id) if isinstance(user_id, (str, int)) and str(user_id) else ANONYMOUS_USER

    callback_url = user_request.get("callbackUrl")
    if not isinstance(callback_url, str) or not callback_url.strip():
        callback_url = None

    return KakaoRequest(utterance=utterance, user_id=user_id, callback_url=callback_url)


def truncate_text(text: str, limit: int = MAX_TEXT_LEN) -> str:
    """limit자를 넘으면 (limit-1)자 + `…`로 자른다."""
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


# 버튼: 라벨 문자열 하나(라벨 = 전송 문구) 또는 (화면 라벨, 전송 문구) 쌍
Button = str | tuple[str, str]


def quick_replies(buttons: Iterable[Button]) -> list[dict]:
    """버튼 목록을 quickReplies로 만든다. 최대 10개, 라벨은 14자로 자른다.

    문자열이면 그 문구가 그대로 전송되고, (라벨, 전송 문구) 쌍이면 화면에는 라벨만 보인다.
    """
    result = []
    for button in list(buttons)[:MAX_QUICK_REPLIES]:
        label, message = button if isinstance(button, tuple) else (button, button)
        result.append(
            {
                "label": label[:MAX_LABEL_LEN],
                "action": "message",
                "messageText": message,
            }
        )
    return result


def multi_text_response(texts: Iterable[str], buttons: Iterable[Button] | None = None) -> dict:
    """simpleText 말풍선 여러 개(최대 3개)와 (선택) quickReplies로 이루어진 스킬 응답."""
    outputs = [{"simpleText": {"text": truncate_text(t)}} for t in list(texts)[:MAX_OUTPUTS] if t]
    if not outputs:
        outputs = [{"simpleText": {"text": " "}}]
    template: dict[str, Any] = {"outputs": outputs}
    replies = quick_replies(buttons or [])
    if replies:
        template["quickReplies"] = replies
    return {"version": "2.0", "template": template}


def text_response(text: str, buttons: Iterable[Button] | None = None) -> dict:
    """simpleText 하나와 (선택) quickReplies로 이루어진 스킬 응답."""
    return multi_text_response([text], buttons)


_RESULT_RE = re.compile(
    r"^(?P<header>.*?)✅\s*추천\s*\n(?P<rec>.*?)"
    r"(?:\n\s*🌿[^\n]*\n(?P<soft>.*?))?"
    r"(?:\n\s*💡[^\n]*\n(?P<tip>.*))?$",
    re.S,
)

COPY_GUIDE_TWO = (
    "👇 아래 말풍선을 길게 눌러 복사하세요.\n첫 번째는 추천, 두 번째는 조금 더 부드러운 버전이에요."
)
COPY_GUIDE_ONE = "👇 아래 말풍선을 길게 눌러 복사하세요."


def split_result(text: str) -> list[str]:
    """교정 결과를 [안내, 추천 문장, 부드러운 문장] 말풍선으로 나눈다.

    문장 말풍선에는 문장만 넣어서 길게 눌러 그대로 복사할 수 있게 한다.
    형식을 알아볼 수 없으면(오류 문구 등) 말풍선 하나로 그대로 돌려준다.
    """
    m = _RESULT_RE.match(text.strip())
    rec = (m.group("rec") or "").strip() if m else ""
    if not rec:
        return [text]
    header = (m.group("header") or "").strip()
    soft = (m.group("soft") or "").strip()
    tip = (m.group("tip") or "").strip()

    intro = [header] if header else []
    if tip:
        intro.append(f"💡 {tip}")
    intro.append(COPY_GUIDE_TWO if soft else COPY_GUIDE_ONE)
    parts = ["\n\n".join(intro), rec]
    if soft:
        parts.append(soft)
    return parts


def result_response(text: str, buttons: Iterable[Button] | None = None) -> dict:
    """교정 결과용 응답: 복사하기 쉽게 말풍선을 나눈다."""
    return multi_text_response(split_result(text), buttons)


def callback_ack_response(text: str) -> dict:
    """콜백 모드에서 즉시 돌려주는 응답."""
    return {"version": "2.0", "useCallback": True, "data": {"text": text}}
