#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["anthropic>=2.17,<3", "pillow>=11"]
# ///
import argparse
import base64
import io
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request
from PIL import Image

# ~/.claude/scripts의 링크를 따라가 저장소 루트의 .env 사용
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
LOG_DIR = ENV_PATH.parent / "logs"
# 컴퓨터마다 따로 켜고 끄도록 구글 드라이브와 공유하는 logs 대신 저장소 루트에 꺼짐 표시
OFF_PATH = ENV_PATH.parent / ".delegate-off"

# 작업 유형별 모델 고정 (실패해도 상위 모델 재시도 없음)
TASKS = {
    "extract": {"model": "claude-haiku-5-5", "effort": "low", "max_tokens": 16000, "fetch_uses": 5, "fetch_tokens": 8000},
    "build": {"model": "claude-opus-5-5", "effort": "high", "max_tokens": 64000, "fetch_uses": 20, "fetch_tokens": 20000},
    "research": {"model": "claude-opus-5-5", "effort": "xhigh", "max_tokens": 64000, "fetch_uses": 20, "fetch_tokens": 20000},
}

# Haiku 5.5는 프롬프트 10만 토큰 초과 시 입력, 출력 요율 5배
EXTRACT_LIMIT = 100_000
# 100만 토큰당 달러 (입력, 출력), 웹 페이지 읽기는 토큰 요금 외 추가 요금 없음
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-opus-5-5": (4.00, 20.00)}
# 분할 목표 크기 (한도 근처 재분할 반복 방지용 여유)
CHUNK_TARGET = 80_000
# 서버 도구 반복이 길어 pause_turn으로 멈췄을 때 이어서 요청하는 횟수 상한
MAX_CONTINUATIONS = 5
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
# 모델이 처리하는 최대 긴 변 (넘는 이미지는 줄여서 전송, 8000px과 20장 초과 요청의 3000px 거절 방지)
MAX_EDGE = 2576
# API 요청당 이미지 장수 한도
MAX_IMAGES = 600


def load_key() -> str:
    """
    Claude Code 세션 인증과 섞이지 않도록 ANTHROPIC_API_KEY 대신 .env의 CREDIT_API_KEY만 사용
    """
    if ENV_PATH.is_file():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == "CREDIT_API_KEY":
                value = value.strip().strip("\"'")
                if value:
                    return value
    sys.exit(f"CREDIT_API_KEY가 없습니다: {ENV_PATH} (.env.example 참고)")


def web_tools(task: str, cfg: dict) -> list[dict]:
    """
    추가 요금 없는 웹 페이지 읽기만 허용 (웹 검색은 검색당 과금이라 제외)
    """
    tool = {
        "type": "web_fetch_20260318",
        "name": "web_fetch",
        "max_uses": cfg["fetch_uses"],
        "max_content_tokens": cfg["fetch_tokens"],
    }
    # 코드 실행을 거친 읽기는 max_uses에 잡히지 않아 10만 토큰 한도 계산이 깨지므로 직접 읽기만 허용
    if task == "extract":
        tool["allowed_callers"] = ["direct"]
    return [tool]


def split_text(text: str, max_chars: int) -> list[str]:
    pieces, cur = [], ""
    for line in text.splitlines(keepends=True):
        # 한 줄이 한도보다 긴 경우 글자 단위 분할
        while len(line) > max_chars:
            if cur:
                pieces.append(cur)
                cur = ""
            pieces.append(line[:max_chars])
            line = line[max_chars:]
        if len(cur) + len(line) > max_chars:
            pieces.append(cur)
            cur = ""
        cur += line
    if cur:
        pieces.append(cur)
    return pieces


def pack(docs: list[tuple[str, str]], max_chars: int) -> list[list[str]]:
    chunks, cur, size = [], [], 0
    for path, text in docs:
        pieces = split_text(text, max_chars)
        for k, piece in enumerate(pieces, 1):
            part = f' part="{k}/{len(pieces)}"' if len(pieces) > 1 else ""
            block = f'<file path="{path}"{part}>\n{piece}\n</file>'
            if cur and size + len(block) > max_chars:
                chunks.append(cur)
                cur, size = [], 0
            cur.append(block)
            size += len(block)
    if cur:
        chunks.append(cur)
    return chunks


def render(prompt: str, blocks: list[str], part: tuple[int, int] | None = None) -> str:
    if part:
        prompt += f"\n\n(전체 입력을 {part[1]}개로 나눈 것 중 {part[0]}번째 부분)"
    # 긴 입력 뒤에 지시를 두는 편이 응답 품질이 좋음
    return "\n\n".join([*blocks, prompt])


def image_blocks(label: str, path: Path) -> list[dict]:
    raw = path.read_bytes()
    with Image.open(path) as img:
        if max(img.size) > MAX_EDGE:
            fmt = img.format
            img.thumbnail((MAX_EDGE, MAX_EDGE))
            buf = io.BytesIO()
            img.save(buf, format=fmt)
            raw = buf.getvalue()
    data = base64.standard_b64encode(raw).decode()
    # 결과에서 이미지를 파일 경로로 가리킬 수 있도록 경로 표시를 이미지 앞에 배치
    return [
        {"type": "text", "text": f'<image path="{label}"/>'},
        {"type": "image", "source": {"type": "base64", "media_type": IMAGE_TYPES[path.suffix.lower()], "data": data}},
    ]


def attach(images: list[list[dict]], text: str) -> list[dict]:
    return [block for blocks in images for block in blocks] + [{"type": "text", "text": text}]


def count(client: anthropic.Anthropic, model: str, text: str | list[dict], tools: list[dict]) -> int:
    return client.messages.count_tokens(
        model=model, messages=[{"role": "user", "content": text}], **({"tools": tools} if tools else {})
    ).input_tokens


def plan_extract(client, model, prompt, docs, tools, reserve: int) -> list[str]:
    # 웹 페이지 읽기로 늘어날 입력만큼 한도에서 미리 제외
    limit, target = EXTRACT_LIMIT - reserve, CHUNK_TARGET - reserve
    whole = render(prompt, [block for chunk in pack(docs, sys.maxsize) for block in chunk])
    total = count(client, model, whole, tools)
    if total <= limit:
        return [whole]
    if not docs:
        sys.exit(f"프롬프트만으로 {total} 토큰이라 나눌 파일 입력이 없습니다")

    chars_per_token = len(whole) / total
    max_chars = int(target * chars_per_token) - len(prompt)
    while True:
        if max_chars <= 0:
            sys.exit("지시문이 너무 길어 입력을 나눌 수 없습니다")
        chunks = pack(docs, max_chars)
        texts = [render(prompt, c, (i, len(chunks))) for i, c in enumerate(chunks, 1)]
        worst = max(count(client, model, t, tools) for t in texts)
        if worst <= limit:
            return texts
        # 글자당 토큰 추정이 빗나간 만큼 줄여 재분할
        max_chars = int(max_chars * target / worst)


def plan_images(client, model, prompt, docs, images, tools, reserve: int) -> list[list[dict]]:
    """
    이미지를 토큰 한도와 장수 한도 안에서 묶음별로 나누고, 글자 파일은 묶음마다 함께 전달
    """
    target = CHUNK_TARGET - reserve
    blocks = [block for chunk in pack(docs, sys.maxsize) for block in chunk]
    base = count(client, model, render(prompt, blocks), tools)
    if base > target:
        sys.exit("이미지와 함께 넘기는 글자 입력이 너무 커 나눌 수 없습니다 (글자 파일은 따로 위임)")

    # 해상도별로 다른 이미지 토큰을 장마다 측정
    empty = count(client, model, [{"type": "text", "text": "."}], [])
    groups, cur, size = [], [], base
    for image in images:
        cost = count(client, model, image + [{"type": "text", "text": "."}], []) - empty
        if cur and (size + cost > target or len(cur) == MAX_IMAGES):
            groups.append(cur)
            cur, size = [], base
        cur.append(image)
        size += cost
    groups.append(cur)

    if len(groups) == 1:
        return [attach(groups[0], render(prompt, blocks))]
    return [attach(g, render(prompt, blocks, (i, len(groups)))) for i, g in enumerate(groups, 1)]


def tally(stats: dict, model: str, usage, batch: bool) -> None:
    """
    사용 기록용 토큰과 예상 비용 누적
    """
    rate_in, rate_out = PRICES[model]
    if model == TASKS["extract"]["model"] and usage.input_tokens > EXTRACT_LIMIT:
        rate_in, rate_out = rate_in * 5, rate_out * 5
    cost = (usage.input_tokens * rate_in + usage.output_tokens * rate_out) / 1_000_000
    stats["requests"] += 1
    stats["input_tokens"] += usage.input_tokens
    stats["output_tokens"] += usage.output_tokens
    stats["web_fetches"] += usage.server_tool_use.web_fetch_requests if usage.server_tool_use else 0
    stats["cost_usd"] += cost * 0.5 if batch else cost


def text_of(message, label: str) -> str:
    if message.stop_reason in ("refusal", "max_tokens"):
        print(f"경고: {label} 응답 중단 ({message.stop_reason})", file=sys.stderr)
    return "".join(b.text for b in message.content if b.type == "text")


def run_direct(client, cfg, texts: list[str], tools: list[dict], stats: dict) -> list[str]:
    outputs = []
    for i, text in enumerate(texts, 1):
        messages = [{"role": "user", "content": text}]
        parts = []
        for _ in range(MAX_CONTINUATIONS):
            # 긴 출력의 HTTP 시간 초과 방지용 스트리밍
            with client.messages.stream(
                model=cfg["model"],
                max_tokens=cfg["max_tokens"],
                output_config={"effort": cfg["effort"]},
                messages=messages,
                **({"tools": tools} if tools else {}),
            ) as stream:
                message = stream.get_final_message()
            tally(stats, cfg["model"], message.usage, False)
            parts.append(text_of(message, f"부분 {i}"))
            if message.stop_reason != "pause_turn":
                break
            # 멈춘 응답을 그대로 이어 붙여 재요청하면 서버가 이어서 진행
            messages.append({"role": "assistant", "content": message.content})
        else:
            print(f"경고: 부분 {i} 이어하기 상한 도달로 결과 일부 누락 가능", file=sys.stderr)
        outputs.append("".join(parts))
    return outputs


def run_batch(client, cfg, texts: list[str], tools: list[dict], stats: dict) -> tuple[list[str], bool]:
    batch = client.messages.batches.create(
        requests=[
            Request(
                custom_id=f"part-{i}",
                params=MessageCreateParamsNonStreaming(
                    model=cfg["model"],
                    max_tokens=cfg["max_tokens"],
                    output_config={"effort": cfg["effort"]},
                    messages=[{"role": "user", "content": text}],
                    **({"tools": tools} if tools else {}),
                ),
            )
            for i, text in enumerate(texts, 1)
        ]
    )
    print(f"Batch 제출: {batch.id} (완료까지 대기, 최대 24시간)", file=sys.stderr)
    while batch.processing_status != "ended":
        time.sleep(30)
        batch = client.messages.batches.retrieve(batch.id)

    results = {}
    for r in client.messages.batches.results(batch.id):
        if r.result.type == "succeeded":
            tally(stats, cfg["model"], r.result.message.usage, True)
            results[r.custom_id] = text_of(r.result.message, r.custom_id)
            if r.result.message.stop_reason == "pause_turn":
                print(f"경고: {r.custom_id} 웹 읽기 도중 멈춰 결과 일부 누락 가능", file=sys.stderr)

    # 결과는 순서 없이 도착하므로 custom_id 기준 정렬, 실패분은 표시만 하고 재시도 없음
    outputs, failed = [], False
    for i in range(1, len(texts) + 1):
        if f"part-{i}" in results:
            outputs.append(results[f"part-{i}"])
        else:
            failed = True
            outputs.append(f"[부분 {i} 처리 실패]")
            print(f"오류: 부분 {i} 처리 실패", file=sys.stderr)
    return outputs, failed


def write_log(now: datetime, record: dict, texts: dict) -> None:
    """
    scripts/usage.html용 사용 기록 저장, 구글 드라이브로 여러 컴퓨터가 함께 쓰는 logs에서 두 컴퓨터가 같은 파일을 고치지 않도록 컴퓨터 이름 폴더에 저장
    """
    # 네트워크에 따라 바뀌는 호스트 이름 대신 맥의 고정 이름 사용
    machine = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True).stdout.strip() or socket.gethostname()
    rid, month = f"{now:%Y%m%d-%H%M%S}-{os.getpid()}", f"{now:%Y-%m}"
    folder = LOG_DIR / machine
    (folder / month).mkdir(parents=True, exist_ok=True)
    js = lambda value: json.dumps(value, ensure_ascii=False)
    # 지시문과 결과의 기록별 파일 분리, 드라이브 앱이 고칠 때마다 통째로 다시 올리는 월별 파일을 작게 유지
    key = f"{machine}/{rid}"
    (folder / month / f"{rid}.js").write_text(f"(window.texts = window.texts || {{}})[{js(key)}] = {js(texts)};\n", encoding="utf-8")
    with (folder / f"{month}.js").open("a", encoding="utf-8") as f:
        # scripts/usage.html이 서버 없이 script 태그로 바로 읽도록 JS 한 줄로 저장
        f.write(f"(window.rows = window.rows || []).push({js({**record, 'machine': machine, 'id': rid})});\n")
    # 폴더 목록을 읽지 못하는 대시보드가 불러올 컴퓨터 이름 등록 (install.sh도 같은 형식으로 등록)
    machines, line = LOG_DIR / "machines.js", f"(window.machines = window.machines || []).push({js(machine)});\n"
    if not machines.is_file() or line not in machines.read_text(encoding="utf-8"):
        with machines.open("a", encoding="utf-8") as f:
            f.write(line)


def main() -> None:
    parser = argparse.ArgumentParser(description="토큰이 많이 드는 작업을 Claude API 크레딧으로 위임")
    parser.add_argument("--task", choices=TASKS)
    parser.add_argument("--prompt")
    parser.add_argument("--files", nargs="+", default=[])
    parser.add_argument("--out")
    parser.add_argument("--batch", action="store_true")
    parser.add_argument("--web", action="store_true", help="프롬프트와 파일 속 URL, 읽은 페이지의 링크 읽기 허용")
    switch = parser.add_mutually_exclusive_group()
    switch.add_argument("--off", action="store_true", help="이 컴퓨터에서 위임 끄기")
    switch.add_argument("--on", action="store_true", help="위임 다시 켜기")
    args = parser.parse_args()

    if args.off:
        OFF_PATH.touch()
        print("위임을 껐습니다 (켜기: ~/.claude/scripts/delegate.py --on)")
        return
    if args.on:
        OFF_PATH.unlink(missing_ok=True)
        print("위임을 켰습니다")
        return
    # 꺼짐 상태는 API 요청과 사용 기록 전에 종료
    if OFF_PATH.exists():
        sys.exit("위임이 꺼져 있습니다 (켜기: ~/.claude/scripts/delegate.py --on)")
    if args.task is None or args.prompt is None:
        parser.error("--task와 --prompt가 필요합니다")

    docs, images = [], []
    for f in args.files:
        path = Path(f).expanduser()
        if not path.is_file():
            sys.exit(f"파일을 찾을 수 없습니다: {f}")
        if path.suffix.lower() in IMAGE_TYPES:
            images.append(image_blocks(f, path))
        else:
            docs.append((f, path.read_text(encoding="utf-8", errors="replace")))

    cfg = TASKS[args.task]
    tools = web_tools(args.task, cfg) if args.web else []
    client = anthropic.Anthropic(api_key=load_key())
    failed = False
    stats = {"requests": 0, "input_tokens": 0, "output_tokens": 0, "web_fetches": 0, "cost_usd": 0.0}
    started, error, result = time.time(), None, None
    try:
        try:
            if args.task == "extract":
                reserve = cfg["fetch_uses"] * cfg["fetch_tokens"] if args.web else 0
                if images:
                    texts = plan_images(client, cfg["model"], args.prompt, docs, images, tools, reserve)
                else:
                    texts = plan_extract(client, cfg["model"], args.prompt, docs, tools, reserve)
            else:
                texts = [render(args.prompt, pack(docs, sys.maxsize)[0] if docs else [])]
                if images:
                    texts = [attach(images, texts[0])]
            if args.batch:
                outputs, failed = run_batch(client, cfg, texts, tools, stats)
            else:
                outputs = run_direct(client, cfg, texts, tools, stats)
        except anthropic.AuthenticationError:
            sys.exit(f"API 키 인증 실패: {ENV_PATH}의 CREDIT_API_KEY 확인 필요")
        except anthropic.RateLimitError as e:
            sys.exit(f"요청 한도 초과: {e.message}")
        except anthropic.APIStatusError as e:
            sys.exit(f"API 오류 ({e.status_code}): {e.message}")
        except anthropic.APIConnectionError:
            sys.exit("네트워크 연결 실패")
        if len(outputs) == 1:
            result = outputs[0]
        else:
            result = "\n\n".join(f"## 부분 {i}/{len(outputs)}\n\n{o}" for i, o in enumerate(outputs, 1))
    except BaseException as e:
        error = str(e.code) if isinstance(e, SystemExit) else type(e).__name__
        raise
    finally:
        now = datetime.now()
        # 중간에 실패해도 이미 과금된 요청이 기록에 남도록 종료 직전 기록
        record = {
            "time": now.isoformat(timespec="seconds"),
            "task": args.task,
            "model": cfg["model"],
            "batch": args.batch,
            "web": args.web,
            "files": len(docs),
            "images": len(images),
            **stats,
            "seconds": round(time.time() - started, 1),
            "error": error or ("일부 부분 처리 실패" if failed else None),
        }
        # 기록 실패로 이미 과금된 결과를 잃지 않도록 경고만 출력
        try:
            write_log(now, record, {"prompt": args.prompt, "paths": args.files, "result": result})
        except OSError as e:
            print(f"경고: 사용 기록 저장 실패 ({e})", file=sys.stderr)

    if args.out:
        out = Path(args.out).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(result, encoding="utf-8")
        print(out)
    else:
        print(result)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
