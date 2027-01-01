"""실패 시 로그 자동 수집 (v0.9).

실행기(웹·앱·API·음성·스크립트)는 TC가 실패하면 case["_log"]에 그 순간의 로그 문자열을 남긴다.
여기서는 그 로그를 ① 민감 정보를 가리고 ② 너무 길면 끝부분만 남기고 ③ 오류로 보이는 줄을
'원인 후보'로 뽑아 ④ 파일로 저장한다. 판정은 하지 않는다: 원인 후보는 사람이 볼 곳을 좁혀 주는 용도.
"""
import re
from pathlib import Path

MAX_LINES = 400  # 실패 직전 로그만 있으면 충분하고, Jira 첨부가 너무 커지지 않게

# 키=값, 키: 값, "키": "값" 형태의 민감 값. 'Bearer xxx'처럼 값 앞에 인증 방식이 붙는 경우도 같이 가린다
_SECRET = re.compile(
    r"(?i)((?:authorization|cookie|set-cookie|x-api-key|api[_-]?key|access[_-]?token|refresh[_-]?token|token"
    r"|password|passwd|pwd|secret|session(?:id)?)[\"']?\s*[:=]\s*[\"']?)((?:bearer|basic)\s+)?[^\s\"',;&]+")
# 로그 수준이 오류인 줄, 흔한 오류 단어, 4xx·5xx 응답
_HINT = re.compile(
    r"(?i)\[(?:error|fatal|severe)\]|\s[EF]\s+[\w.$-]+\s*:|\b[EF]/[\w.$-]+|\w*(?:error|exception)\b|\b(?:fatal|crash(?:ed)?|anr|failed|failure"
    r"|denied|refused|timed out|timeout(?!\s*/)|unreachable|not found)\b|응답 [45]\d\d|요청 실패|페이지 오류")


def clean(text, secrets=()):
    """TC 변수로 쓴 비밀번호 값과, 로그에 흔히 찍히는 토큰·쿠키 값을 ****로 바꾼다."""
    for s in secrets:
        if s:
            text = text.replace(s, "****")
    return _SECRET.sub(lambda m: m.group(1) + (m.group(2) or "") + "****", text)


def hints(text, n=5):
    """오류로 보이는 줄을 중복 없이 최대 n개. 실패 시점에 가까운 줄 우선, 외부(광고·추적) 요청 줄은 자리가 남을 때만."""
    seen, own, ext = set(), [], []
    for i, line in enumerate(reversed(text.splitlines())):
        line = line.strip()
        key = re.sub(r"^\S*\d\d:\d\d:\d\d\S*\s*", "", line)[:120]  # 시각만 다른 같은 줄은 하나로
        if not line or key in seen or "[이동]" in line or not _HINT.search(line):  # 이동 기록은 주소 속 단어에 걸릴 뿐
            continue
        seen.add(key)
        short = re.sub(r"\?\S{30,}", "?…", line)[:200]  # 추적용 긴 주소 값은 원인 후보에선 생략 (파일엔 그대로)
        (ext if "(외부)" in line else own).append((i, short))
    picked = own[:n] + ext[:max(0, n - len(own))]
    return [x for _, x in sorted(picked, reverse=True)]


NO_APP_ERROR = "(앱 로그에는 오류 줄이 없음 → 앱이 오류 없이 잘못 동작한 화면·동작 결함일 가능성. 기기 전체 로그는 첨부 파일)"


def save(case_id, text, folder, secrets=(), hint_text=None):
    """로그를 가리고 잘라서 저장한다. (파일 경로, 원인 후보 목록)을 돌려준다. 로그가 없으면 (None, []).
    hint_text를 주면 원인 후보는 그 안에서만 찾는다 (예: 기기 전체 로그 중 테스트 앱이 남긴 줄)."""
    if not text or not text.strip():
        return None, []
    lines = clean(text, secrets).splitlines()
    if len(lines) > MAX_LINES:
        lines = [f"... (앞부분 {len(lines) - MAX_LINES}줄 생략: 실패 직전 {MAX_LINES}줄만 남김)"] + lines[-MAX_LINES:]
    body = "\n".join(lines)
    found = hints(body) if hint_text is None else (hints(clean(hint_text, secrets)) or [NO_APP_ERROR])
    Path(folder).mkdir(parents=True, exist_ok=True)
    path = Path(folder) / f"{case_id}_log.txt"
    head = ["ARIS 실패 로그", f"TC: {case_id}", ""]
    if found:
        head += ["[원인 후보] 오류로 보이는 줄 (판정이 아니라 먼저 볼 곳)", *[f"  - {h}" for h in found], ""]
    path.write_text("\n".join(head + ["[로그]", body]) + "\n", encoding="utf-8")
    return str(path), found
