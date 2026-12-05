#!/usr/bin/env python3
import argparse
import base64
import html
import math
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STYLE_VERSION = "1"
FONTS = "https://fonts.googleapis.com/css2?family=Do+Hyeon&family=Noto+Sans+KR:wght@400;500;700;900&family=JetBrains+Mono:wght@400;600&display=swap"
SLUG = re.compile(r"^[a-z][a-z0-9-]*$")
# claude.ai가 주소 해시로 예약한 이름
RESERVED_IDS = {"settings", "sidebar", "customize", "upgrade", "downloads"}
LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
HINT = "맞는 컴포넌트가 없으면 SKILL.md 「컴포넌트 추가」 절차로 라이브러리에 추가"

errors = []


def fail(path, msg):
    errors.append(f"{path}: {msg}")


def plain(s):
    return re.sub(r"\*\*|==|__|`", "", LINK.sub(r"\1", s))


def emphasis(t):
    t = html.escape(t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"==(.+?)==", r"<mark>\1</mark>", t)
    return re.sub(r"__(.+?)__", r"<u>\1</u>", t)


# 글자는 모두 이스케이프한 뒤 정해진 표기만 태그로 변환 (임의 HTML 차단), 코드와 링크 주소는 강조 표기 변환 제외
def inline(s):
    out = []
    for part in re.split(r"(`[^`]+`|\[[^\]]+\]\(https?://[^)\s]+\))", s):
        if len(part) > 2 and part[0] == part[-1] == "`":
            out.append(f"<code>{html.escape(part[1:-1])}</code>")
        elif (m := LINK.fullmatch(part)):
            out.append(f'<a href="{html.escape(m.group(2))}" target="_blank" rel="noopener">{emphasis(m.group(1))}</a>')
        else:
            out.append(emphasis(part))
    return "".join(out)


def keys(obj, path, required, optional=()):
    if not isinstance(obj, dict):
        fail(path, "객체여야 함")
        return {}
    for k in required:
        if k not in obj:
            fail(path, f"{k} 필요")
    for k in obj:
        if k not in required and k not in optional:
            fail(path, f"모르는 항목 {k}. {HINT}")
    return obj


def text(v, path, limit):
    if not isinstance(v, str) or not v.strip():
        fail(path, "비어 있지 않은 글자여야 함")
        return ""
    n = len(plain(v))
    if n > limit:
        fail(path, f"{n}자, {limit}자 이하로 줄이거나 details로 접기")
    return inline(v)


# 태그가 들어갈 수 없는 자리(탭 제목, 입력창 안내)용, 표기 변환 없이 이스케이프만
def raw(v, path, limit):
    text(v, path, limit)
    return html.escape(v) if isinstance(v, str) else ""


def items(v, path, lo, hi):
    if not isinstance(v, list):
        fail(path, f"{lo}~{hi}개 목록이어야 함")
        return []
    if not lo <= len(v) <= hi:
        fail(path, f"{len(v)}개, {lo}~{hi}개여야 함")
    return v


def choice(v, path, allowed):
    if v not in allowed:
        fail(path, f"{', '.join(allowed)} 중 하나여야 함")
        return allowed[0]
    return v


def url(v, path):
    if not isinstance(v, str) or not re.match(r"^https?://\S+$", v):
        fail(path, "http(s) 주소여야 함")
        return "#"
    return html.escape(v)


def b_answer(b, p, ctx):
    keys(b, p, ["text"])
    return f'<p class="answer">{text(b.get("text"), p + ".text", 120)}</p>'


def b_text(b, p, ctx):
    keys(b, p, ["text"])
    return f'<p>{text(b.get("text"), p + ".text", 220)}</p>'


def b_note(b, p, ctx):
    keys(b, p, ["text"])
    return f'<p class="muted">{text(b.get("text"), p + ".text", 200)}</p>'


def b_meter(b, p, ctx):
    keys(b, p, ["percent", "label"])
    pct = b.get("percent")
    if not isinstance(pct, (int, float)) or isinstance(pct, bool) or not 0 <= pct <= 100:
        fail(p + ".percent", "0~100 숫자여야 함")
        pct = 0
    label = text(b.get("label"), p + ".label", 60)
    return f'<div class="meter"><div class="meter-track" role="img" aria-label="{html.escape(plain(b.get("label") or ""))}"><i style="width:{pct:g}%"></i></div><small>{label}</small></div>'


def b_points(b, p, ctx):
    keys(b, p, ["items"])
    hi, limit = (8, 200) if ctx["in_details"] else (3, 100)
    lis = "".join(f"<li>{text(t, f'{p}.items[{i}]', limit)}</li>" for i, t in enumerate(items(b.get("items"), p + ".items", 1, hi)))
    return f'<ul class="pts">{lis}</ul>'


def b_box(b, p, ctx):
    keys(b, p, ["tone", "title", "text"])
    tone = choice(b.get("tone"), p + ".tone", ["red", "warn", "good"])
    return f'<div class="box {tone}"><b>{text(b.get("title"), p + ".title", 30)}</b><span>{text(b.get("text"), p + ".text", 200)}</span></div>'


def b_details(b, p, ctx):
    keys(b, p, ["summary", "blocks"])
    if ctx["in_details"]:
        fail(p, "details 안에 details 금지")
    ctx["in_details"] = True
    inner = "\n".join(block(x, f"{p}.blocks[{i}]", ctx) for i, x in enumerate(items(b.get("blocks"), p + ".blocks", 1, 6)))
    ctx["in_details"] = False
    return f'<details><summary>더 보기: {text(b.get("summary"), p + ".summary", 60)}</summary><div>{inner}</div></details>'


def b_nums(b, p, ctx):
    keys(b, p, ["items"])
    out = []
    for i, it in enumerate(items(b.get("items"), p + ".items", 2, 4)):
        q = f"{p}.items[{i}]"
        it = keys(it, q, ["value", "label"])
        out.append(f'<div class="num"><strong>{text(it.get("value"), q + ".value", 14)}</strong><small>{text(it.get("label"), q + ".label", 60)}</small></div>')
    return f'<div class="nums">{"".join(out)}</div>'


def b_steps(b, p, ctx):
    keys(b, p, ["items"])
    lis = "".join(f"<li><span>{text(t, f'{p}.items[{i}]', 140)}</span></li>" for i, t in enumerate(items(b.get("items"), p + ".items", 2, 6)))
    return f'<ol class="steps">{lis}</ol>'


def b_formula(b, p, ctx):
    keys(b, p, ["items"])
    out = []
    for i, it in enumerate(items(b.get("items"), p + ".items", 2, 4)):
        q = f"{p}.items[{i}]"
        it = keys(it, q, ["title", "text"])
        out.append(f'<div class="f"><b>{text(it.get("title"), q + ".title", 12)}</b><span>{text(it.get("text"), q + ".text", 120)}</span></div>')
    return f'<div class="formula">{"".join(out)}</div>'


def cell(c, p):
    if isinstance(c, dict):
        c = keys(c, p, ["tag", "text"], ["note"])
        tone = choice(c.get("tag"), p + ".tag", ["ok", "chk", "no"])
        note = f' {text(c["note"], p + ".note", 100)}' if "note" in c else ""
        return f'<span class="tag {tone}">{text(c.get("text"), p + ".text", 16)}</span>{note}'
    return text(c, p, 120)


def b_table(b, p, ctx):
    keys(b, p, ["columns", "rows"])
    cols = items(b.get("columns"), p + ".columns", 2, 5)
    head = "".join(f"<th>{text(c, f'{p}.columns[{i}]', 20)}</th>" for i, c in enumerate(cols))
    rows = []
    for r, row in enumerate(items(b.get("rows"), p + ".rows", 1, 30)):
        q = f"{p}.rows[{r}]"
        if not isinstance(row, list) or len(row) != len(cols):
            fail(q, f"칸 수가 열 수({len(cols)})와 같아야 함")
            continue
        rows.append("<tr>" + "".join(f"<td>{cell(c, f'{q}[{i}]')}</td>" for i, c in enumerate(row)) + "</tr>")
    return f'<div class="tbl"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def b_rank(b, p, ctx):
    keys(b, p, ["items"])
    out = []
    for i, it in enumerate(items(b.get("items"), p + ".items", 2, 10)):
        q = f"{p}.items[{i}]"
        it = keys(it, q, ["value", "text"])
        out.append(f'<div class="rank-row"><span class="v">{text(it.get("value"), q + ".value", 10)}</span><span>{text(it.get("text"), q + ".text", 120)}</span></div>')
    return f'<div class="rank">{"".join(out)}</div>'


def b_code(b, p, ctx):
    keys(b, p, ["text"])
    t = b.get("text")
    if not isinstance(t, str) or not t.strip():
        fail(p + ".text", "비어 있지 않은 글자여야 함")
        t = ""
    elif t.count("\n") >= 30:
        fail(p + ".text", "30줄 이하여야 함")
    return f"<pre><code>{html.escape(t)}</code></pre>"


def b_checklist(b, p, ctx):
    keys(b, p, ["items"])
    ctx["scripts"].add("check")
    out = []
    for i, t in enumerate(items(b.get("items"), p + ".items", 1, 5)):
        ctx["check_n"] += 1
        cid = f"t{ctx['check_n']}"
        out.append(f'<label for="{cid}"><input type="checkbox" id="{cid}"><span>{text(t, f"{p}.items[{i}]", 100)}</span></label>')
    return f'<div class="check">{"".join(out)}</div>'


def b_copy(b, p, ctx):
    keys(b, p, ["items"])
    ctx["scripts"].add("copy")
    out = []
    for i, it in enumerate(items(b.get("items"), p + ".items", 1, 10)):
        q = f"{p}.items[{i}]"
        it = keys(it, q, ["label", "text"])
        out.append(f'<div class="copy-item"><div><small>{text(it.get("label"), q + ".label", 40)}</small><q>{text(it.get("text"), q + ".text", 300)}</q></div><button class="copy-btn" type="button">복사</button></div>')
    return f'<div class="copy-list">{"".join(out)}</div>'


# 소리 파일은 data URI로 넣어 로컬과 아티팩트 모두 페이지 안에서 재생
def b_audio(b, p, ctx):
    keys(b, p, ["items"])
    out = []
    for i, it in enumerate(items(b.get("items"), p + ".items", 1, 12)):
        q = f"{p}.items[{i}]"
        it = keys(it, q, ["label", "src"], ["note"])
        f = ctx["base"] / str(it.get("src"))
        player = ""
        if f.suffix.lower() != ".mp3" or not f.is_file():
            fail(q + ".src", "페이지 JSON 옆의 mp3 파일이어야 함")
        elif f.stat().st_size > 600_000:
            fail(q + ".src", "600KB 이하로 줄여야 함 (96kbps 모노 권장)")
        else:
            player = f'<audio controls preload="none" src="data:audio/mpeg;base64,{base64.b64encode(f.read_bytes()).decode()}"></audio>'
        note = f'<small>{text(it["note"], q + ".note", 80)}</small>' if "note" in it else ""
        out.append(f'<div class="audio-item"><b>{text(it.get("label"), q + ".label", 40)}</b>{note}{player}</div>')
    return f'<div class="audio-list">{"".join(out)}</div>'


def b_videos(b, p, ctx):
    keys(b, p, ["items"])
    figs = ""
    for i, v in enumerate(items(b.get("items"), p + ".items", 1, 6)):
        q = f"{p}.items[{i}]"
        keys(v, q, ["src", "caption"])
        src = v.get("src")
        # 페이지 옆 폴더의 mp4, webm만 (상위 폴더와 바깥 주소 금지)
        if not isinstance(src, str) or ".." in src or not re.match(r"^[\w./-]+\.(mp4|webm)$", src):
            fail(q + ".src", "페이지 기준 상대 경로의 mp4, webm이어야 함")
            src = ""
        figs += f'<figure><video controls loop playsinline preload="metadata" src="{html.escape(src)}"></video><figcaption>{text(v.get("caption"), q + ".caption", 60)}</figcaption></figure>'
    return f'<div class="videos">{figs}</div>'


def num(v, path, lo=None, hi=None, null=False):
    if v is None and null:
        return None
    if not isinstance(v, (int, float)) or isinstance(v, bool) or (lo is not None and v < lo) or (hi is not None and v > hi):
        rng = f"{'' if lo is None else lo}~{'' if hi is None else hi}"
        fail(path, f"숫자({rng})여야 함" + (", 모르면 null" if null else ""))
        return 0
    return v


# 그림 위 작은 제목(무엇을 보여 주는 그림인지 한 줄). 새 시각화 부품만 씀
def viz(b, p, inner):
    if "title" not in b:
        return inner
    return f'<div class="viz"><h4 class="viz-t">{text(b["title"], p + ".title", 30)}</h4>{inner}</div>'


# 찬반처럼 두 쪽으로 갈리는 비율. 가운데 남는 몫(유보, 모름, 못 본 숫자)은 빗금, 점선이 50%
def b_poll(b, p, ctx):
    keys(b, p, ["items"], ["left", "right", "title"])
    left = raw(b.get("left", "찬성"), p + ".left", 6)
    right = raw(b.get("right", "반대"), p + ".right", 6)
    rows = []
    for i, it in enumerate(items(b.get("items"), p + ".items", 1, 6)):
        q = f"{p}.items[{i}]"
        it = keys(it, q, ["label", "yes", "no"], ["note"])
        y = num(it.get("yes"), q + ".yes", 0, 100, null=True)
        n = num(it.get("no"), q + ".no", 0, 100, null=True)
        if (y or 0) + (n or 0) > 100:
            fail(q, "두 쪽 합이 100을 넘음")
        note = f'<small>{text(it["note"], q + ".note", 40)}</small>' if "note" in it else ""
        show = lambda v: "못 봄" if v is None else f"{v:g}"
        aria = f"{left} {show(y)}, {right} {show(n)}"
        # 0인 칸은 그리지 않음 (남은 틈과 둥근 모서리가 끊겨 보임)
        seg = (f'<i class="y" style="width:{y:g}%"></i>' if y else "") + ('<i class="r"></i>' if (y or 0) + (n or 0) < 100 else "") + (f'<i class="n" style="width:{n:g}%"></i>' if n else "")
        rows.append(f'<div class="poll-row"><div class="poll-head"><b>{text(it.get("label"), q + ".label", 30)}</b>{note}</div>'
                    f'<div class="poll-bar" role="img" aria-label="{html.escape(plain(it.get("label") or ""))}: {aria}" title="{aria}">'
                    f'{seg}<span class="poll-mid"></span></div>'
                    f'<div class="poll-nums"><span>{left} <b>{show(y)}</b></span><span>{right} <b>{show(n)}</b></span></div></div>')
    key = f'<div class="poll-key"><span><i class="y"></i>{left}</span><span><i class="r"></i>그 밖(유보, 모름, 못 본 숫자)</span><span><i class="n"></i>{right}</span><span><i class="m"></i>50%</span></div>'
    return viz(b, p, f'<div class="poll">{"".join(rows)}{key}</div>')


# 크기를 견주는 가로 막대. 막대 길이는 가장 큰 값 기준, 클래스는 목록형 .bar-row와 겹치지 않게 vbar
def b_bars(b, p, ctx):
    keys(b, p, ["items"], ["title"])
    its = items(b.get("items"), p + ".items", 2, 10)
    vals = [num(it.get("value") if isinstance(it, dict) else None, f"{p}.items[{i}].value", 0) for i, it in enumerate(its)]
    top = max(vals + [0]) or 1
    out = []
    for i, it in enumerate(its):
        q = f"{p}.items[{i}]"
        it = keys(it, q, ["label", "value"], ["show"])
        shown = text(it["show"], q + ".show", 10) if "show" in it else html.escape(f"{vals[i]:,g}")
        out.append(f'<div class="vbar-row"><span class="vbar-label">{text(it.get("label"), q + ".label", 80)}</span>'
                   f'<div class="vbar-track" role="img" aria-label="{html.escape(plain(it.get("label") or ""))}: {html.escape(plain(it.get("show") or f"{vals[i]:g}"))}"><i style="width:{(max(vals[i] / top * 100, 1) if vals[i] > 0 else 0):.1f}%"></i></div><b class="vbar-v">{shown}</b></div>')
    return viz(b, p, f'<div class="vbars">{"".join(out)}</div>')


# 가로 일정선. 칸은 같은 간격(날짜 간격 아님), state는 done(일어난 일), now(지금), plan(예정)
def b_timeline(b, p, ctx):
    keys(b, p, ["items"], ["title"])
    lis = []
    for i, it in enumerate(items(b.get("items"), p + ".items", 2, 8)):
        q = f"{p}.items[{i}]"
        it = keys(it, q, ["date", "label"], ["state"])
        st = choice(it.get("state", "done"), q + ".state", ["done", "now", "plan"])
        lis.append(f'<li class="{st}"><i></i><b>{text(it.get("date"), q + ".date", 10)}</b><span>{text(it.get("label"), q + ".label", 24)}</span></li>')
    key = '<div class="tl-key"><span><i class="done"></i>일어난 일</span><span><i class="now"></i>지금</span><span><i class="plan"></i>예정</span></div>'
    return viz(b, p, f'<div class="tl-wrap"><ol class="tl">{"".join(lis)}</ol>{key}</div>')


def _tick(v):
    if v >= 10000:
        return f"{v / 10000:g}만"
    if v >= 1000:
        return f"{v / 1000:g}천"
    return f"{v:g}"


# 두 기준으로 놓는 점 지도. 점 이름은 짧게, 강조(accent)는 한두 점만
def b_scatter(b, p, ctx):
    keys(b, p, ["x", "y", "items"], ["zone", "title"])
    ax = keys(b.get("x"), p + ".x", ["label", "min", "max"])
    ay = keys(b.get("y"), p + ".y", ["label", "min", "max"], ["log"])
    xl, yl = text(ax.get("label"), p + ".x.label", 30), text(ay.get("label"), p + ".y.label", 30)
    x0, x1 = num(ax.get("min"), p + ".x.min"), num(ax.get("max"), p + ".x.max")
    y0, y1 = num(ay.get("min"), p + ".y.min"), num(ay.get("max"), p + ".y.max")
    log = ay.get("log") is True
    if x1 <= x0 or y1 <= y0 or (log and y0 <= 0):
        fail(p, "min이 max보다 작아야 함(log는 0보다 큰 min)")
        x0, x1, y0, y1, log = 0, 1, 0, 1, False
    W, H, L, R, T, B = 680, 340, 66, 24, 14, 46
    pw, ph = W - L - R, H - T - B
    fy = (lambda v: math.log10(v)) if log else (lambda v: v)
    X = lambda v: L + (min(max(v, x0), x1) - x0) / (x1 - x0) * pw
    Y = lambda v: T + ph - (fy(min(max(v, y0), y1)) - fy(y0)) / (fy(y1) - fy(y0)) * ph
    g = []
    if "zone" in b:
        z = keys(b["zone"], p + ".zone", ["x0", "x1", "y0", "y1", "label"])
        zx0, zx1, zy0, zy1 = (num(z.get(k), f"{p}.zone.{k}") for k in ("x0", "x1", "y0", "y1"))
        if log and min(zy0, zy1) <= 0:
            fail(p + ".zone", "log 축의 y는 0보다 커야 함")
            zy0, zy1 = y0, y1
        g.append(f'<rect class="sc-zone" x="{X(zx0):.1f}" y="{Y(zy1):.1f}" width="{X(zx1) - X(zx0):.1f}" height="{Y(zy0) - Y(zy1):.1f}" rx="8"/>'
                 f'<text class="sc-zl" x="{X(zx0) + 8:.1f}" y="{Y(zy1) + 18:.1f}">{html.escape(plain(z.get("label") or ""))}</text>')
        text(z.get("label"), p + ".zone.label", 20)
    yt = [10 ** k for k in range(math.ceil(math.log10(y0)), math.floor(math.log10(y1)) + 1)] if log else [y0 + (y1 - y0) * k / 4 for k in range(5)]
    for v in yt:
        g.append(f'<line class="sc-grid" x1="{L}" x2="{L + pw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/><text class="sc-ax" x="{L - 8}" y="{Y(v) + 4:.1f}" text-anchor="end">{_tick(v)}</text>')
    for k in range(5):
        v = x0 + (x1 - x0) * k / 4
        g.append(f'<line class="sc-grid" x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{T}" y2="{T + ph}"/><text class="sc-ax" x="{X(v):.1f}" y="{T + ph + 16}" text-anchor="middle">{_tick(v)}</text>')
    g.append(f'<text class="sc-ax" x="{L + pw / 2}" y="{H - 6}" text-anchor="middle">{html.escape(plain(ax.get("label") or ""))}</text>')
    g.append(f'<text class="sc-ax" x="14" y="{T + ph / 2}" text-anchor="middle" transform="rotate(-90 14 {T + ph / 2})">{html.escape(plain(ay.get("label") or ""))}</text>')
    for i, it in enumerate(items(b.get("items"), p + ".items", 2, 12)):
        q = f"{p}.items[{i}]"
        it = keys(it, q, ["label", "x", "y"], ["tone"])
        tone = choice(it.get("tone", "fg"), q + ".tone", ["accent", "fg", "muted"])
        vx, vy = num(it.get("x"), q + ".x"), num(it.get("y"), q + ".y")
        if log and vy <= 0:
            fail(q + ".y", "log 축은 0보다 커야 함")
            vy = y0
        lab = html.escape(plain(it.get("label") or ""))
        text(it.get("label"), q + ".label", 14)
        cx, cy = X(vx), Y(vy)
        right = cx > L + pw * 0.78
        g.append(f'<g class="sc-pt {tone}"><title>{lab}: {html.escape(f"{vx:g}")}, {html.escape(_tick(vy) if log else f"{vy:g}")}</title>'
                 f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="7"/><text x="{cx + (-12 if right else 12):.1f}" y="{cy + 4:.1f}" text-anchor="{"end" if right else "start"}">{lab}</text></g>')
    return viz(b, p, f'<div class="sc"><svg viewBox="0 0 {W} {H}" role="img" aria-label="{xl and html.escape(plain(ax.get("label")))} 대 {html.escape(plain(ay.get("label") or ""))}">{"".join(g)}</svg></div>')


# 신호등 비교표: 줄마다 후보, 칸마다 기준. 큰 점(✓ 좋음, △ 보통, ✕ 나쁨, ? 모름)과 짧은 말, 끝 칸은 결론 태그
def b_signals(b, p, ctx):
    keys(b, p, ["columns", "rows"], ["title"])
    cols = items(b.get("columns"), p + ".columns", 1, 4)
    head = "<th></th>" + "".join(f"<th>{text(c, f'{p}.columns[{i}]', 12)}</th>" for i, c in enumerate(cols)) + "<th>결론</th>"
    mark = {"good": "✓", "mid": "△", "bad": "✕", "none": "?"}
    rows = []
    for r, row in enumerate(items(b.get("rows"), p + ".rows", 1, 8)):
        q = f"{p}.rows[{r}]"
        row = keys(row, q, ["name", "cells", "result"])
        cells = items(row.get("cells"), q + ".cells", len(cols), len(cols))
        tds = ""
        for i, c in enumerate(cells):
            c = keys(c, f"{q}.cells[{i}]", ["level", "text"])
            lv = choice(c.get("level"), f"{q}.cells[{i}].level", list(mark))
            tds += f'<td><span class="sig {lv}" aria-hidden="true">{mark[lv]}</span><small>{text(c.get("text"), f"{q}.cells[{i}].text", 12)}</small></td>'
        res = keys(row.get("result"), q + ".result", ["tag", "text"])
        tag = choice(res.get("tag"), q + ".result.tag", ["ok", "chk", "no"])
        rows.append(f'<tr><th scope="row">{text(row.get("name"), q + ".name", 20)}</th>{tds}<td><span class="tag {tag}">{text(res.get("text"), q + ".result.text", 12)}</span></td></tr>')
    key = '<div class="sig-key"><span><i class="sig good">✓</i>좋음</span><span><i class="sig mid">△</i>보통</span><span><i class="sig bad">✕</i>나쁨</span><span><i class="sig none">?</i>아직 모름</span></div>'
    return viz(b, p, f'<div class="tbl"><table class="sig-t"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>{key}')


BLOCKS = {
    "answer": b_answer, "text": b_text, "note": b_note, "points": b_points, "box": b_box, "details": b_details,
    "nums": b_nums, "steps": b_steps, "formula": b_formula, "table": b_table, "rank": b_rank,
    "code": b_code, "checklist": b_checklist, "copy": b_copy, "meter": b_meter, "audio": b_audio, "videos": b_videos,
    "poll": b_poll, "bars": b_bars, "timeline": b_timeline, "scatter": b_scatter, "signals": b_signals,
}


def block(b, p, ctx):
    kind = b.get("type") if isinstance(b, dict) else None
    if kind not in BLOCKS:
        fail(p, f"type은 {', '.join(BLOCKS)} 중 하나. {HINT}")
        return ""
    return BLOCKS[kind]({k: v for k, v in b.items() if k != "type"}, p, ctx)


def new_id(sid, p, ctx):
    if not isinstance(sid, str) or not SLUG.match(sid) or sid in RESERVED_IDS or sid.startswith("comment-"):
        fail(p, "영어 소문자, 숫자, 하이픈만 (settings 등 예약어 제외)")
        return "x"
    if sid in ctx["ids"]:
        fail(p, f"{sid} 중복")
    ctx["ids"].add(sid)
    return sid


# 버전 화면 안의 단락은 바로가기 칩이 없어 nav를 받지 않음
def section(s, p, ctx, nav=True):
    s = keys(s, p, ["id", "eyebrow", "title", "blocks"] + (["nav"] if nav else []))
    sid = new_id(s.get("id"), p + ".id", ctx)
    if nav:
        ctx["nav"].append((sid, text(s.get("nav"), p + ".nav", 10)))
    blocks = items(s.get("blocks"), p + ".blocks", 1, 7)
    kinds = [b.get("type") for b in blocks if isinstance(b, dict)]
    for k in ("answer", "text"):
        if kinds.count(k) > 1:
            fail(p + ".blocks", f"{k}는 단락 바깥에 1개까지, 나머지는 details로 접기")
    body = "\n".join(block(b, f"{p}.blocks[{i}]", ctx) for i, b in enumerate(blocks))
    return (f'<section id="{sid}">\n<span class="eyebrow">{text(s.get("eyebrow"), p + ".eyebrow", 30)}</span>\n'
            f'<h2>{text(s.get("title"), p + ".title", 40)}</h2>\n{body}\n</section>')


def footer(v):
    spans = "".join(f"<span>{text(t, f'footer[{i}]', 220)}</span>" for i, t in enumerate(items(v, "footer", 1, 4)))
    return f"<footer>{spans}</footer>"


def hero(v, p):
    h = keys(v, p, ["items"], ["eyebrow", "text"])
    lis = "".join(f"<li>{text(t, f'{p}.items[{i}]', 50)}</li>" for i, t in enumerate(items(h.get("items"), p + ".items", 3, 4)))
    eyebrow = text(h["eyebrow"], p + ".eyebrow", 30) if "eyebrow" in h else "1분 요약 · 이것만 기억하세요"
    para = f'<p>{text(h["text"], p + ".text", 160)}</p>' if "text" in h else ""
    return f'''<section class="hero" aria-label="1분 요약">
<span class="eyebrow">{eyebrow}</span>
<ol>{lis}</ol>
{para}
</section>'''


# 회차처럼 같은 형식으로 쌓이는 기록은 versions로 나눠 버전 리모컨으로 한 번에 하나만 표시
def versions(page, ctx):
    chips, panels = [], []
    for i, v in enumerate(items(page.get("versions"), "versions", 2, 10)):
        p = f"versions[{i}]"
        v = keys(v, p, ["id", "nav", "hero", "sections"])
        vid = new_id(v.get("id"), p + ".id", ctx)
        on = ' class="on" aria-current="true"' if i == 0 else ""
        chips.append(f'<a href="#{vid}"{on}>{text(v.get("nav"), p + ".nav", 10)}</a>')
        secs = "\n\n".join(section(s, f"{p}.sections[{j}]", ctx, nav=False) for j, s in enumerate(items(v.get("sections"), p + ".sections", 1, 10)))
        panels.append(f'<div class="ver" id="{vid}"{" hidden" if i else ""}>\n{hero(v.get("hero"), p + ".hero")}\n\n{secs}\n</div>')
    ctx["scripts"].add("versions")
    bar = f'<div class="bar"><nav class="remote" aria-label="버전">{"".join(chips)}</nav></div>'
    return bar, "\n\n".join(panels)


def doc(page, ctx):
    need = ["versions"] if "versions" in page else ["hero", "sections"]
    keys(page, "page", ["layout", "audience", "title", "eyebrow", "h1", "footer"] + need, ["lead", "intro"])
    lead = f'<p class="muted">{text(page["lead"], "lead", 80)}</p>' if "lead" in page else ""
    if "intro" in ctx:
        lead = f'<p class="intro">{ctx["intro"]}</p>\n' + lead
    if "versions" in page:
        nav, body = versions(page, ctx)
    else:
        sections = "\n\n".join(section(s, f"sections[{i}]", ctx) for i, s in enumerate(items(page.get("sections"), "sections", 1, 10)))
        links = "".join(f'<a href="#{sid}">{label}</a>' for sid, label in ctx["nav"])
        nav = f'<nav aria-label="바로가기">{links}</nav>'
        body = f"{hero(page.get('hero'), 'hero')}\n\n{sections}"
    head = f'''<header>
<span class="eyebrow">{text(page.get("eyebrow"), "eyebrow", 50)}</span>
<h1>{text(page.get("h1"), "h1", 30)}</h1>
{lead}'''
    # 버전 리모컨은 화면 위에 고정되도록 머리 밖에 둠
    if "versions" in page:
        head += f"\n</header>\n\n{nav}"
    else:
        head += f"\n{nav}\n</header>"
    return f'''<div class="wrap">

{head}

{body}

{footer(page.get("footer"))}

</div>'''


IMG_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


# 근거 그림은 data URI로 넣어 페이지 밖으로 나가지 않고 확인, 출처 주소는 링크 없이 글자로만
def evidence(v, p, ctx):
    out = ""
    for i, ev in enumerate(items(v, p, 1, 8)):
        q = f"{p}[{i}]"
        ev = keys(ev, q, ["title"], ["date", "text", "img", "src"])
        img = ""
        if "img" in ev:
            f = ctx["base"] / str(ev["img"])
            kind = IMG_TYPES.get(f.suffix.lower())
            if not kind or not f.is_file():
                fail(q + ".img", "페이지 JSON 옆의 jpg, png, webp 파일이어야 함")
            elif f.stat().st_size > 300_000:
                fail(q + ".img", "300KB 이하로 줄여야 함 (가로 640 이하)")
            else:
                data = base64.b64encode(f.read_bytes()).decode()
                img = f'<img src="data:{kind};base64,{data}" alt="{html.escape(plain(ev.get("title") or ""))}" loading="lazy">'
        date = f' <small>{text(ev["date"], q + ".date", 16)}</small>' if "date" in ev else ""
        body = f'<p>{text(ev["text"], q + ".text", 220)}</p>' if "text" in ev else ""
        src = f'<small class="ev-src">{raw(ev["src"], q + ".src", 160)}</small>' if "src" in ev else ""
        out += (f'<figure class="ev-item{" has-img" if img else ""}">{img}'
                f'<figcaption><b>{text(ev.get("title"), q + ".title", 40)}</b>{date}{body}{src}</figcaption></figure>')
    return f'<details class="ev"><summary>근거 자료 {len(v) if isinstance(v, list) else 0}개</summary><div class="ev-list">{out}</div></details>'


def card(c, p, ctx):
    c = keys(c, p, ["name", "one"], ["badges", "info", "links", "pick", "evidence"])
    badges = ""
    for i, bd in enumerate(items(c.get("badges", []), p + ".badges", 0, 5)):
        q = f"{p}.badges[{i}]"
        bd = keys(bd, q, ["text", "tone"])
        tone = choice(bd.get("tone"), q + ".tone", ["accent", "line", "ok", "warn", "new"])
        badges += f'<span class="b {tone}">{text(bd.get("text"), q + ".text", 16)}</span>'
    info = ""
    for i, pair in enumerate(items(c.get("info", []), p + ".info", 0, 6)):
        q = f"{p}.info[{i}]"
        if not isinstance(pair, list) or len(pair) != 2:
            fail(q, "[이름, 내용] 두 칸이어야 함")
            continue
        info += f"<dt>{text(pair[0], q + '[0]', 6)}</dt><dd>{text(pair[1], q + '[1]', 160)}</dd>"
    links = ""
    for i, ln in enumerate(items(c.get("links", []), p + ".links", 0, 4)):
        q = f"{p}.links[{i}]"
        ln = keys(ln, q, ["text", "url"])
        links += f'<a href="{url(ln.get("url"), q + ".url")}" target="_blank" rel="noopener">{text(ln.get("text"), q + ".text", 20)}</a>'
    # 카드 고르기 체크, 체크한 카드 이름은 페이지 picked 칸에 모여 복사로 전달
    if "pick" in c:
        ctx["pick_n"] += 1
        pid = f"p{ctx['pick_n']}"
        badges += (f'<label class="pick" for="{pid}"><input type="checkbox" id="{pid}" data-name="{html.escape(plain(c.get("name") or ""))}">'
                   f'<span>{text(c["pick"], p + ".pick", 10)}</span></label>')
    return (f'<article class="card"><div class="card-top"><span class="card-name">{text(c.get("name"), p + ".name", 40)}</span>{badges}</div>'
            f'<p class="card-one">{text(c.get("one"), p + ".one", 120)}</p>'
            + (f'<dl class="info">{info}</dl>' if info else "")
            + (f'<div class="card-links">{links}</div>' if links else "")
            + (evidence(c["evidence"], p + ".evidence", ctx) if "evidence" in c else "")
            + "</article>")


def catalog(page, ctx):
    keys(page, "page", ["layout", "audience", "title", "h1", "summary", "groups", "footer"], ["eyebrow", "lead", "search", "intro", "picked", "filters"])
    ctx["scripts"].add("search")
    # 카드에 실제로 붙은 배지 글자로만 거를 수 있음. 없는 글자를 고르면 늘 빈 결과라 빌드에서 막음
    all_cards = [c for grp in page.get("groups") or [] if isinstance(grp, dict)
                 for c in grp.get("cards") or [] if isinstance(c, dict)]
    tones, counts = {}, {}
    for c in all_cards:
        for bd in {bd.get("text"): bd for bd in c.get("badges") or [] if isinstance(bd, dict)}.values():
            tones.setdefault(bd.get("text"), bd.get("tone"))
            counts[bd.get("text")] = counts.get(bd.get("text"), 0) + 1
    filters = ""
    flts = items(page.get("filters", []), "filters", 0, 3)
    for f, flt in enumerate(flts):
        q = f"filters[{f}]"
        flt = keys(flt, q, ["label", "options"])
        label = text(flt.get("label"), q + ".label", 8)
        opts = f'<li role="option" id="so-{f}-0" data-v="" aria-selected="true">전체<span class="cnt">{len(all_cards)}</span></li>'
        for i, o in enumerate(items(flt.get("options"), q + ".options", 1, 8)):
            if o not in tones:
                fail(f"{q}.options[{i}]", "카드 badges에 같은 text가 있어야 함")
                continue
            v = text(o, f"{q}.options[{i}]", 16)
            opts += (f'<li role="option" id="so-{f}-{i + 1}" data-v="{html.escape(plain(o))}" aria-selected="false">'
                     f'<span class="b {tones[o]}">{v}</span><span class="cnt">{counts[o]}</span></li>')
        # 영상 도구함과 같은 모양의 고르기 상자, 오른쪽 끝 상자는 목록을 왼쪽으로 펼쳐 화면 밖으로 안 나감
        filters += (f'<div class="sel"><button type="button" class="sel-btn" id="sb-{f}" aria-haspopup="listbox" aria-expanded="false">'
                    f'<span class="sel-k">{label}</span><span class="sel-v">전체</span></button>'
                    f'<ul class="sel-list" role="listbox" tabindex="-1" aria-labelledby="sb-{f}" hidden>{opts}</ul></div>')
    if filters:
        ctx["scripts"].add("filter")
    sums = ""
    opts_all = {o for flt in flts if isinstance(flt, dict) for o in flt.get("options") or []}
    for i, it in enumerate(items(page.get("summary"), "summary", 2, 4)):
        q = f"summary[{i}]"
        it = keys(it, q, ["value", "label"], ["filter"])
        inner = f'<b>{text(it.get("value"), q + ".value", 12)}</b><span>{text(it.get("label"), q + ".label", 20)}</span>'
        # 숫자 칸을 누르면 검색을 비우고 그 선택지로 거름, 빈 글자는 전체 보기
        if "filter" in it:
            v = it["filter"]
            if not isinstance(v, str) or (v and v not in opts_all):
                fail(q + ".filter", "빈 글자(전체) 또는 filters의 options 중 하나여야 함")
                continue
            ctx["scripts"].add("sumfilter")
            sums += f'<button type="button" class="sum" data-filter="{html.escape(v)}">{inner}</button>'
        else:
            sums += f'<div class="sum">{inner}</div>'
    groups = ""
    remote = ""
    for g, grp in enumerate(items(page.get("groups"), "groups", 1, 20)):
        q = f"groups[{g}]"
        grp = keys(grp, q, ["title", "cards"])
        cards = items(grp.get("cards"), q + ".cards", 1, 60)
        inner = "".join(card(c, f"{q}.cards[{i}]", ctx) for i, c in enumerate(cards))
        title = text(grp.get("title"), q + ".title", 20)
        groups += f'<div class="group" id="grp-{g + 1}"><div class="group-title"><h2>{title}</h2><small>{len(cards)}개</small></div><div class="cards">{inner}</div></div>'
        remote += f'<a href="#grp-{g + 1}">{title} <small>{len(cards)}</small></a>'
    # 묶음이 둘 이상이면 검색창 아래 고정된 바로가기 줄로 묶음 사이를 이동
    if isinstance(page.get("groups"), list) and len(page["groups"]) > 1:
        ctx["scripts"].add("remote")
        remote = f'<nav class="remote" aria-label="묶음 바로가기">{remote}</nav>'
    else:
        remote = ""
    eyebrow = f'<span class="eyebrow">{text(page["eyebrow"], "eyebrow", 50)}</span>' if "eyebrow" in page else ""
    lead = f'<p class="muted">{text(page["lead"], "lead", 80)}</p>' if "lead" in page else ""
    if "intro" in ctx:
        lead = f'<p class="intro">{ctx["intro"]}</p>\n' + lead
    search = raw(page["search"], "search", 40) if "search" in page else "이름이나 쓰임으로 찾기"
    picked = ""
    if "picked" in page:
        if not ctx["pick_n"]:
            fail("picked", "pick 달린 카드가 하나 이상 있어야 함")
        ctx["scripts"].update({"pick", "copy"})
        picked = (f'<div class="picked"><div><small>{text(page["picked"], "picked", 30)} <b id="pick-n">0</b>개</small>'
                  f'<q id="pick-out">아직 없어요</q></div><button class="copy-btn" type="button">복사</button></div>')
    elif ctx["pick_n"]:
        fail("picked", "pick 달린 카드가 있으면 체크 결과 칸 이름(picked) 필요")
    return f'''<div class="wrap wide">

<header>
{eyebrow}
<h1>{text(page.get("h1"), "h1", 30)}</h1>
{lead}
</header>

<div class="summary">{sums}</div>

{picked}

<div class="bar" role="search"><div class="bar-row"><input id="q" type="search" placeholder="{search}" aria-label="찾기">{filters}</div>{remote}</div>

{groups}

<p class="empty" id="empty" hidden>찾는 항목이 없어요. 검색어를 바꿔 보세요.</p>

{footer(page.get("footer"))}

</div>'''


SCRIPTS = {
    # 체크 상태는 보는 사람 브라우저에만 저장, 저장 불가여도 페이지는 정상 표시
    "check": """document.querySelectorAll('.check input').forEach(function(el){
  try{ if(localStorage.getItem('todo-'+el.id)==='1') el.checked=true; }catch(e){}
  el.addEventListener('change',function(){ try{ localStorage.setItem('todo-'+el.id, el.checked?'1':'0'); }catch(e){} });
});""",
    # 클립보드 거부 시 글자 선택으로 대체
    "copy": """document.querySelectorAll('.copy-btn').forEach(function(btn){
  btn.addEventListener('click',function(){
    var q=btn.parentElement.querySelector('q');
    function done(){btn.textContent='복사됨';setTimeout(function(){btn.textContent='복사'},1500)}
    function pick(){var r=document.createRange();r.selectNodeContents(q);var s=getSelection();s.removeAllRanges();s.addRange(r);btn.textContent='선택됨'}
    try{navigator.clipboard.writeText(q.textContent).then(done,pick)}catch(e){pick()}
  });
});""",
    # 고른 상태는 보는 사람 브라우저에만 저장, 체크한 카드 이름을 쉼표로 이어 결과 칸에 표시
    "pick": """(function(){
  var boxes=document.querySelectorAll('.pick input'), out=document.getElementById('pick-out'), n=document.getElementById('pick-n');
  function show(){
    var names=[]; boxes.forEach(function(el){ if(el.checked) names.push(el.dataset.name); });
    n.textContent=names.length; out.textContent=names.length?names.join(', '):'아직 없어요';
  }
  boxes.forEach(function(el){
    try{ if(localStorage.getItem('pick-'+document.title+'-'+el.id)==='1') el.checked=true; }catch(e){}
    el.addEventListener('change',function(){ try{ localStorage.setItem('pick-'+document.title+'-'+el.id, el.checked?'1':'0'); }catch(e){} show(); });
  });
  show();
})();""",
    # 키보드(위아래, Home, End, Enter, Esc)로도 고르고, 고른 값은 change 이벤트로 검색 스크립트에 알림
    "filter": """(function(){
  var open=null;
  function close(focus){
    if(!open) return; var s=open; open=null;
    s.querySelector('.sel-list').hidden=true;
    s.querySelector('.sel-btn').setAttribute('aria-expanded','false');
    if(focus) s.querySelector('.sel-btn').focus();
  }
  function act(s,li){
    s.querySelectorAll('li').forEach(function(x){ x.classList.toggle('act',x===li); });
    s.querySelector('.sel-list').setAttribute('aria-activedescendant',li.id);
    li.scrollIntoView({block:'nearest'});
  }
  function show(s){
    close(false); open=s;
    var list=s.querySelector('.sel-list');
    list.hidden=false; s.querySelector('.sel-btn').setAttribute('aria-expanded','true');
    act(s,list.querySelector('[aria-selected="true"]')); list.focus();
  }
  function choose(s,li){
    s.dataset.v=li.dataset.v;
    s.querySelectorAll('li').forEach(function(x){ x.setAttribute('aria-selected',x===li?'true':'false'); });
    var v=s.querySelector('.sel-v'); v.textContent='';
    v.appendChild(li.dataset.v?li.firstElementChild.cloneNode(true):document.createTextNode('전체'));
    s.classList.toggle('on',!!li.dataset.v);
    close(true); s.dispatchEvent(new Event('change'));
  }
  document.querySelectorAll('.sel').forEach(function(s){
    var btn=s.querySelector('.sel-btn'), list=s.querySelector('.sel-list');
    btn.addEventListener('click',function(){ open===s?close(true):show(s); });
    btn.addEventListener('keydown',function(e){ if(e.key==='ArrowDown'||e.key==='ArrowUp'){ e.preventDefault(); show(s); } });
    list.addEventListener('click',function(e){ var li=e.target.closest('li'); if(li) choose(s,li); });
    list.addEventListener('mousemove',function(e){ var li=e.target.closest('li'); if(li) act(s,li); });
    list.addEventListener('keydown',function(e){
      var o=[].slice.call(list.querySelectorAll('li')), i=o.findIndex(function(x){ return x.classList.contains('act'); });
      if(e.key==='ArrowDown'){ e.preventDefault(); act(s,o[Math.min(i+1,o.length-1)]); }
      else if(e.key==='ArrowUp'){ e.preventDefault(); act(s,o[Math.max(i-1,0)]); }
      else if(e.key==='Home'){ e.preventDefault(); act(s,o[0]); }
      else if(e.key==='End'){ e.preventDefault(); act(s,o[o.length-1]); }
      else if(e.key==='Enter'||e.key===' '){ e.preventDefault(); choose(s,o[i]); }
      else if(e.key==='Escape'){ e.preventDefault(); close(true); }
      else if(e.key==='Tab'){ close(false); }
    });
  });
  document.addEventListener('click',function(e){ if(open&&!open.contains(e.target)) close(false); });
})();""",
    # 고정된 검색 막대 높이만큼 띄워 이동하고, 지금 보는 묶음의 버튼에 표시
    "remote": """(function(){
  var bar=document.querySelector('.bar'), chips=document.querySelectorAll('.remote a');
  chips.forEach(function(a){
    a.addEventListener('click',function(e){
      var g=document.getElementById(a.getAttribute('href').slice(1)); if(!g) return;
      e.preventDefault();
      window.scrollTo({top:g.getBoundingClientRect().top+scrollY-bar.offsetHeight-8,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
    });
  });
  function mark(){
    var cur=null, edge=bar.getBoundingClientRect().bottom+24;
    document.querySelectorAll('.group').forEach(function(g){ if(!g.hidden&&g.getBoundingClientRect().top<=edge) cur=g.id; });
    chips.forEach(function(a){
      var on=a.getAttribute('href')==='#'+cur; a.classList.toggle('on',on);
      if(on) a.setAttribute('aria-current','true'); else a.removeAttribute('aria-current');
    });
  }
  addEventListener('scroll',mark,{passive:true}); mark();
})();""",
    # 고른 버전 화면만 보이고, 내려 읽던 중이면 그 버전 첫머리로 이동
    "versions": """(function(){
  var bar=document.querySelector('.bar'), chips=document.querySelectorAll('.remote a'), vers=document.querySelectorAll('.ver');
  chips.forEach(function(a){
    a.addEventListener('click',function(e){
      e.preventDefault();
      var id=a.getAttribute('href').slice(1), cur=null;
      vers.forEach(function(v){ v.hidden=v.id!==id; if(v.id===id) cur=v; });
      chips.forEach(function(c){
        var on=c===a; c.classList.toggle('on',on);
        if(on) c.setAttribute('aria-current','true'); else c.removeAttribute('aria-current');
      });
      var top=cur.getBoundingClientRect().top+scrollY-bar.offsetHeight-8;
      if(scrollY>top) window.scrollTo({top:top});
    });
  });
})();""",
    "sumfilter": """(function(){
  var q=document.getElementById('q');
  document.querySelectorAll('button.sum').forEach(function(b){
    b.addEventListener('click',function(){
      var v=b.dataset.filter;
      q.value='';
      document.querySelectorAll('.sel').forEach(function(s){
        var li=[].filter.call(s.querySelectorAll('li'),function(x){ return x.dataset.v===v; })[0]||s.querySelector('li[data-v=""]');
        li.click();
      });
      q.dispatchEvent(new Event('input'));
    });
  });
})();""",
    "search": """(function(){
  var q=document.getElementById('q'), empty=document.getElementById('empty'), sels=document.querySelectorAll('.sel');
  function apply(){
    var w=q.value.trim().toLowerCase(), any=false, want=[];
    sels.forEach(function(s){ if(s.dataset.v) want.push(s.dataset.v); });
    document.querySelectorAll('.group').forEach(function(g){
      var n=0;
      g.querySelectorAll('.card').forEach(function(c){
        var tags=[].map.call(c.querySelectorAll('.b'),function(b){return b.textContent});
        var hit=(!w||c.textContent.toLowerCase().indexOf(w)>=0)&&want.every(function(v){return tags.indexOf(v)>=0});
        c.hidden=!hit; if(hit)n++;
      });
      g.hidden=n===0; if(n)any=true;
      var chip=document.querySelector('.remote a[href="#'+g.id+'"]');
      if(chip){ chip.hidden=n===0; chip.querySelector('small').textContent=n; }
    });
    empty.hidden=any;
    dispatchEvent(new Event('scroll'));
  }
  q.addEventListener('input',apply);
  sels.forEach(function(s){ s.addEventListener('change',apply); });
})();""",
}


# 링크만 받은 사람은 대화 맥락이 없어 무슨 문서인지 첫머리 설명 필수
def audience(page, ctx):
    who = choice(page.get("audience"), "audience", ["self", "shared"])
    intro = page.get("intro")
    if who == "shared":
        if intro is None:
            fail("intro", "shared 문서는 무슨 문서이고 누가 읽으면 좋은지 intro로 설명 (120자)")
        else:
            ctx["intro"] = text(intro, "intro", 120)
    elif intro is not None:
        ctx["intro"] = text(intro, "intro", 120)


def build(page, base=Path(".")):
    ctx = {"in_details": False, "ids": set(), "nav": [], "scripts": set(), "check_n": 0, "pick_n": 0, "base": base}
    if not isinstance(page, dict):
        fail("page", "객체여야 함")
        return ""
    layout = choice(page.get("layout"), "layout", ["doc", "catalog"])
    audience(page, ctx)
    body = doc(page, ctx) if layout == "doc" else catalog(page, ctx)
    title = raw(page.get("title"), "title", 20)
    css = (HERE / "style.css").read_text(encoding="utf-8")
    scripts = "\n".join(SCRIPTS[k] for k in sorted(ctx["scripts"]))
    return (f'<title>{title}</title>\n<meta name="claude:viewport-fit-sides" content="cover">\n'
            f'<meta name="artifact-style" content="{STYLE_VERSION}">\n'
            f'<link rel="preconnect" href="https://fonts.googleapis.com">\n<link rel="stylesheet" href="{FONTS}">\n'
            f"<style>\n{css}</style>\n\n{body}\n"
            + (f"\n<script>\n{scripts}\n</script>\n" if scripts else ""))


def main():
    ap = argparse.ArgumentParser(description="artifact-style 페이지 JSON을 검사하고 HTML로 변환")
    ap.add_argument("page", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    args = ap.parse_args()
    try:
        page = json.loads(args.page.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        sys.exit(f"페이지 파일을 읽지 못함: {e}")
    out = build(page, args.page.resolve().parent)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(f"형식 오류 {len(errors)}개, HTML을 만들지 않음")
    dest = args.out or args.page.with_suffix(".html")
    dest.write_text(out, encoding="utf-8")
    print(dest)


if __name__ == "__main__":
    main()
