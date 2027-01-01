"""실행 한 번의 결과를 보고용 HTML 한 장으로 만든다.

실패 화면은 파일 안에 넣어서(base64) 내려받은 HTML만 공유해도 그대로 보이게 한다.
브라우저 인쇄(Ctrl+P → PDF로 저장)에 맞춘 A4 레이아웃.
"""
import base64
import re
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path

KIND = {"web": "웹", "app": "앱", "api": "API", "script": "스크립트", "voice": "음성"}
STATUS = {"done": "완료", "error": "실행 오류", "blocked": "환경 확인 필요 (실행 보류)", "queued": "대기", "running": "실행 중"}


def _env_skip(r):
    """제품 결함이 아니라 환경 문제로 이슈를 올리지 않은 실패 (사이트 차단, Appium 끊김, 연속 실패 보류)."""
    e = r.get("issue_error") or ""
    return "이슈 등록 안 함" in e or "보류" in e


def _seconds(run):
    try:
        return max(0, round((datetime.fromisoformat(run["finished"]) - datetime.fromisoformat(run["started"])).total_seconds()))
    except (KeyError, TypeError, ValueError):
        return None


def _dur(s):
    return "-" if s is None else (f"{s // 60}분 {s % 60}초" if s >= 60 else f"{s}초")


def _img(run_dir, name):
    p = Path(run_dir) / "artifacts" / (name or "")
    if not name or not p.is_file():
        return ""
    if p.suffix.lower() in (".wav", ".mp3"):
        return f'<p class="note">음성 파일: {escape(name)}</p>'
    return f'<img src="data:image/png;base64,{base64.b64encode(p.read_bytes()).decode()}" alt="{escape(name)} 실패 화면">'


def _voice_tables(res, e):
    """음성 TC의 회차 결과를 소음 조건별 · 화자별로 합쳐 인식률 표를 만든다."""
    by = {"소음 조건": {}, "화자": {}}
    for r in res:
        for st in r.get("voice_stats") or []:
            for title, key in (("소음 조건", st["noise"]), ("화자", st["speaker"])):
                ok, tot = by[title].get(key, (0, 0))
                by[title][key] = (ok + st["ok"], tot + st["total"])
    if not by["화자"]:
        return ""
    models = sorted({st.get("model", "small") for r in res for st in r.get("voice_stats") or []})
    def order(k):  # 깨끗 → 소음 종류별, 시끄러워지는 순(dB 큰 것부터)
        m = re.match(r"(.+) (-?[\d.]+)dB$", k)
        return (0, "", 0) if k == "깨끗" else (1, m[1], -float(m[2])) if m else (2, k, 0)
    out = []
    for title, d in by.items():
        if len(d) < 2 and title == "소음 조건" and "깨끗" in d:
            continue  # 소음 없는 실행이면 소음 표는 생략
        rows = "".join(
            f'<tr><td>{e(k)}</td><td>{ok}/{tot}</td><td><div style="background:#e5e7eb;border-radius:4px;width:160px">'
            f'<div style="background:{"#16a34a" if ok / tot >= .8 else "#d97706" if ok / tot >= .5 else "#dc2626"};'
            f'width:{ok / tot * 100:.0f}%;height:12px;border-radius:4px"></div></div></td><td><b>{ok / tot * 100:.0f}%</b></td></tr>'
            for k, (ok, tot) in sorted(d.items(), key=lambda kv: order(kv[0])))
        out.append(f"<h3>{title}별</h3><table><thead><tr><th>{title}</th><th>통과/인식 횟수</th><th></th><th>인식률</th></tr></thead><tbody>{rows}</tbody></table>")
    return f"<h2>음성 인식률 요약</h2><p class=\"note\">인식 모델: Whisper {e(", ".join(models))} · 반복·여러 화자 TC는 회차마다 1번으로 셉니다.</p>" + "".join(out)


def build(run, run_dir, jira_url=None):
    e = lambda s: escape(str(s if s is not None else ""))
    res, invalid, skipped = run.get("results", []), run.get("invalid", []), run.get("skipped", [])
    fails = [r for r in res if not r["passed"]]
    env_fails = [r for r in fails if _env_skip(r)]
    defects = [r for r in fails if not _env_skip(r)]
    passed = len(res) - len(fails)
    rate = round(passed / len(res) * 100, 1) if res else 0
    kinds = Counter(KIND.get(r["type"], r["type"]) for r in res)
    issue = lambda key: (f'<a href="{e(jira_url)}/browse/{e(key)}">{e(key)}</a>' if jira_url else e(key)) if key else ""

    if run.get("status") == "blocked":
        verdict = ("warn", "실행 보류", "테스트 환경이 준비되지 않아 실행하지 않았습니다. 제품 결함이 아닙니다.")
    elif run.get("status") == "error":
        verdict = ("fail", "실행 오류", "실행 도중 오류로 끝났습니다. 아래 이유를 확인하세요.")
    elif defects:
        verdict = ("fail", f"결함 의심 {len(defects)}건", "재현 확인이 필요한 실패가 있습니다.")
    elif env_fails or invalid:
        verdict = ("warn", "확인 필요", "제품 결함은 없지만 환경 문제나 TC 작성 문제가 있습니다.")
    else:
        verdict = ("pass", "전체 통과", "실행한 TC가 모두 통과했습니다.")

    def fail_card(r, tag):
        errs = "".join(f"<li>{e(x)}</li>" for x in r["errors"])
        note = f'<p class="note">{e(r["issue_error"])}</p>' if r.get("issue_error") else ""
        if r.get("hints"):
            note += '<p class="note"><b>원인 후보 (로그)</b></p><ul class="hints">' + "".join(f"<li>{e(h)}</li>" for h in r["hints"]) + "</ul>"
        if r.get("log"):
            note += f'<p class="note">로그 파일: {e(Path(r["log"]).name)} (실행 기록 폴더 · Jira 첨부)</p>'
        return f'''<article class="card">
  <header><b>{e(r["id"])}</b><span>{e(r["name"])}</span><em class="tag {tag}">{"환경 문제" if tag == "warn" else "결함 의심"}</em>
  <span class="iss">{issue(r.get("issue")) or ("dry-run" if tag == "fail" and not jira_url else "")}</span></header>
  <ul>{errs}</ul>{note}{_img(run_dir, r.get("screenshot"))}</article>'''

    rows = "".join(
        f'<tr><td class="mono">{e(r["id"])}</td><td>{e(KIND.get(r["type"], r["type"]))}</td><td>{e(r["name"])}</td>'
        f'<td><span class="tag {"pass" if r["passed"] else "warn" if _env_skip(r) else "fail"}">{"OK" if r["passed"] else "NG"}</span></td>'
        f'<td>{issue(r.get("issue"))}</td></tr>' for r in res)
    inv_rows = "".join(f'<li><b class="mono">{e(b.get("id") or "행 " + str(b.get("row", "")))}</b> {e(b.get("error"))}</li>' for b in invalid)
    skip_rows = "".join(f'<li><b class="mono">{e(s.get("id"))}</b> {e(s.get("name", ""))} {e(s.get("reason", ""))}</li>' for s in skipped)

    return f'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>ARIS 리포트 · {e(run.get("filename"))}</title>
<style>
  :root {{ --ink:#1F2430; --muted:#5B6375; --line:#E3E6EC; --navy:#1E3A8A; --yellow:#FFC93C;
    --pass:#15803D; --pass-bg:#E8F6EC; --fail:#B42318; --fail-bg:#FDECEA; --warn:#9A5B00; --warn-bg:#FFF4DB; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #F4F5F7; color: var(--ink); font: 14px/1.6 "Noto Sans KR", "맑은 고딕", "Malgun Gothic", sans-serif; }}
  .page {{ max-width: 960px; margin: 24px auto; background: #fff; padding: 40px 44px; border-radius: 16px; }}
  .bar {{ max-width: 960px; margin: 16px auto 0; display: flex; gap: 8px; justify-content: flex-end; }}
  .bar a, .bar button {{ font: inherit; font-size: 13px; padding: 8px 14px; border-radius: 999px; border: 1px solid var(--line); background: #fff; color: var(--navy); cursor: pointer; text-decoration: none; font-weight: 700; }}
  .bar .main {{ background: var(--navy); color: #fff; border-color: var(--navy); }}
  h1 {{ margin: 0; font-size: 24px; color: var(--navy); }} h2 {{ margin: 32px 0 12px; font-size: 16px; color: var(--navy); border-left: 4px solid var(--yellow); padding-left: 10px; break-after: avoid; page-break-after: avoid; }}
  .sub {{ color: var(--muted); margin: 4px 0 0; }}
  .verdict {{ margin-top: 20px; padding: 14px 18px; border-radius: 12px; display: flex; gap: 12px; align-items: baseline; }}
  .verdict b {{ font-size: 18px; }} .verdict.pass {{ background: var(--pass-bg); color: var(--pass); }}
  .verdict.fail {{ background: var(--fail-bg); color: var(--fail); }} .verdict.warn {{ background: var(--warn-bg); color: var(--warn); }}
  .kpis {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; margin-top: 16px; }}
  .kpi {{ border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; }} .kpi p {{ margin: 0; color: var(--muted); font-size: 12px; }}
  .kpi b {{ font-size: 22px; }} .ok {{ color: var(--pass); }} .ng {{ color: var(--fail); }}
  dl {{ display: grid; grid-template-columns: 120px 1fr; gap: 6px 16px; margin: 0; }} dt {{ color: var(--muted); }} dd {{ margin: 0; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }} th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }}
  th {{ color: var(--muted); font-weight: 500; }} tr {{ break-inside: avoid; }} .mono {{ font-family: Consolas, "JetBrains Mono", monospace; }}
  .tag {{ display: inline-block; font-style: normal; font-size: 12px; font-weight: 700; padding: 2px 10px; border-radius: 999px; }}
  .tag.pass {{ background: var(--pass-bg); color: var(--pass); }} .tag.fail {{ background: var(--fail-bg); color: var(--fail); }} .tag.warn {{ background: var(--warn-bg); color: var(--warn); }}
  .card {{ border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; margin-bottom: 12px; break-inside: avoid; }}
  .card header {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }} .card header span:first-of-type {{ flex: 1; }}
  .card ul {{ margin: 8px 0 0; padding-left: 18px; color: var(--fail); font-family: Consolas, monospace; font-size: 12.5px; }}
  .card img {{ display: block; max-width: 100%; max-height: 260px; margin-top: 10px; border: 1px solid var(--line); border-radius: 8px; }}
  .note {{ margin: 6px 0 0; color: var(--warn); font-size: 12.5px; }} .iss {{ font-weight: 700; }}
  .hints {{ margin: 2px 0 0 18px; font: 12px/1.5 ui-monospace, Consolas, monospace; word-break: break-all; }}
  .split {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }} .split .kpi b {{ font-size: 18px; }}
  .msg {{ padding: 12px 16px; border-radius: 12px; background: var(--warn-bg); color: var(--warn); }}
  footer {{ margin-top: 36px; color: var(--muted); font-size: 12px; border-top: 1px solid var(--line); padding-top: 12px; }}
  a {{ color: var(--navy); }}
  @media (max-width: 720px) {{ .page {{ padding: 24px 18px; margin: 12px 8px; }} .kpis {{ grid-template-columns: repeat(2, 1fr); }} .split {{ grid-template-columns: 1fr; }} }}
  @media print {{ @page {{ size: A4; margin: 14mm; }} body {{ background: #fff; }} .bar {{ display: none; }}
    .page {{ margin: 0; padding: 0; max-width: none; border-radius: 0; }} * {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }} }}
</style></head><body>
<div class="bar"><button class="main" type="button" onclick="print()">PDF로 저장 (인쇄)</button><a href="?download=1">HTML 내려받기</a></div>
<main class="page">
<h1>ARIS 실행 리포트</h1>
<p class="sub">{e(run.get("filename"))} · {e((run.get("started") or run.get("created") or "").replace("T", " "))}</p>
<div class="verdict {verdict[0]}"><b>{e(verdict[1])}</b><span>{e(verdict[2])}</span></div>
{f'<p class="msg" style="margin-top:12px">{e(run["error"])}</p>' if run.get("error") else ""}
<div class="kpis">
  <div class="kpi"><p>실행</p><b>{len(res)}</b></div>
  <div class="kpi"><p>통과</p><b class="ok">{passed}</b></div>
  <div class="kpi"><p>실패</p><b class="ng">{len(fails)}</b></div>
  <div class="kpi"><p>통과율</p><b>{rate}%</b></div>
  <div class="kpi"><p>소요 시간</p><b style="font-size:18px">{_dur(_seconds(run))}</b></div>
</div>

<h2>실행 정보</h2>
<dl>
  <dt>TC 파일</dt><dd>{e(run.get("filename"))}</dd>
  <dt>상태</dt><dd>{e(STATUS.get(run.get("status"), run.get("status")))}</dd>
  <dt>시작 · 종료</dt><dd>{e((run.get("started") or "-").replace("T", " "))} ~ {e((run.get("finished") or "-").replace("T", " "))}</dd>
  <dt>유형별 실행</dt><dd>{e(" · ".join(f"{k} {v}건" for k, v in kinds.items()) or "-")}</dd>
  <dt>이슈 등록</dt><dd>{f'Jira (<a href="{e(jira_url)}">{e(jira_url)}</a>)' if jira_url else "dry-run (Jira 미연결: 이슈를 등록하지 않음)"}</dd>
</dl>

<h2>판정 분류</h2>
<div class="split">
  <div class="kpi"><p>결함 의심 (재현 확인 필요)</p><b class="ng">{len(defects)}건</b></div>
  <div class="kpi"><p>환경 문제 (이슈 제외)</p><b style="color:var(--warn)">{len(env_fails)}건</b></div>
  <div class="kpi"><p>TC 작성 오류 · 변환 필요</p><b style="color:var(--warn)">{len(invalid)}건</b></div>
</div>

{_voice_tables(res, e)}
{f"<h2>실패 상세</h2>{''.join(fail_card(r, 'fail') for r in defects)}{''.join(fail_card(r, 'warn') for r in env_fails)}" if fails else ""}
{f"<h2>TC 작성 오류 · 변환 필요</h2><ul>{inv_rows}</ul>" if invalid else ""}
{f"<h2>실행하지 않은 TC</h2><ul>{skip_rows}</ul>" if skipped else ""}
{f'<h2>전체 결과</h2><table><thead><tr><th>TC ID</th><th>유형</th><th>테스트 항목</th><th>결과</th><th>이슈</th></tr></thead><tbody>{rows}</tbody></table>' if res else ""}

<footer>ARIS (Automated Run &amp; Issue System) · 리포트 생성 {datetime.now().strftime("%Y-%m-%d %H:%M")} · 실행 ID {e(run.get("id"))}</footer>
</main></body></html>'''
