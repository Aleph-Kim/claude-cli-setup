#!/usr/bin/env bash
set -euo pipefail

# 실행 위치와 무관하게 저장소 루트 절대 경로 참조
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

AUTO_CONFIRM=false
INSTALL_RULES=true
INSTALL_STATUSLINE=true
INSTALL_SKILLS=true
INSTALL_SCRIPTS=true

show_help() {
  cat <<EOF
사용법: ./install.sh [옵션]

옵션:
  -y, --yes             확인 없이 기존 파일 백업 후 링크
  --rules-only          규칙(RULES.md)만 링크
  --statusline-only     상태표시줄 스크립트만 링크
  --skills-only         스킬만 링크
  --scripts-only        스크립트(delegate.py)만 링크
  -h, --help            도움말
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -y|--yes)
      AUTO_CONFIRM=true
      shift
      ;;
    --rules-only)
      INSTALL_RULES=true
      INSTALL_STATUSLINE=false
      INSTALL_SKILLS=false
      INSTALL_SCRIPTS=false
      shift
      ;;
    --statusline-only)
      INSTALL_RULES=false
      INSTALL_STATUSLINE=true
      INSTALL_SKILLS=false
      INSTALL_SCRIPTS=false
      shift
      ;;
    --skills-only)
      INSTALL_RULES=false
      INSTALL_STATUSLINE=false
      INSTALL_SKILLS=true
      INSTALL_SCRIPTS=false
      shift
      ;;
    --scripts-only)
      INSTALL_RULES=false
      INSTALL_STATUSLINE=false
      INSTALL_SKILLS=false
      INSTALL_SCRIPTS=true
      shift
      ;;
    -h|--help)
      show_help
      exit 0
      ;;
    *)
      echo "알 수 없는 옵션입니다: $1" >&2
      show_help
      exit 1
      ;;
  esac
done

backup_root() {
  # skills 하위 백업의 스킬 오인식 방지를 위한 Claude 홈 백업 폴더 분리
  case "$1" in
    "$HOME/.claude/"*) echo "$HOME/.claude/backup" ;;
    *) echo "$(dirname "$1")/backup" ;;
  esac
}

needs_backup() {
  local src="$1"
  local dest="$2"

  if [ -L "$dest" ] && [ "$dest" -ef "$src" ]; then
    return 1
  fi

  [ -e "$dest" ] || [ -L "$dest" ]
}

confirm_overwrite() {
  if [ "$AUTO_CONFIRM" = true ]; then
    return 0
  fi

  local reply
  # 터미널 대화형 입력과 파이프라인(비대화형) 입력 모두 지원
  if [ -t 0 ]; then
    read -r -p "  기존 파일을 백업하고 덮어쓰시겠습니까? [y/n]: " reply || reply="n"
  else
    read -r reply || reply="n"
  fi

  [[ "$reply" =~ ^[yY]$ ]]
}

safe_link() {
  local src="$1"
  local dest="$2"
  local overwrite="$3"

  if [ ! -e "$src" ]; then
    echo "  원본 파일을 찾을 수 없습니다: $src" >&2
    return 1
  fi

  mkdir -p "$(dirname "$dest")"

  if [ -L "$dest" ] && [ "$dest" -ef "$src" ]; then
    echo "  이미 연결됨: $dest"
    return 0
  fi

  if [ -e "$dest" ] || [ -L "$dest" ]; then
    if [ "$overwrite" != true ]; then
      echo "  건너뜀: $dest"
      return 0
    fi

    local backup_dir
    backup_dir="$(backup_root "$dest")"
    mkdir -p "$backup_dir"
    local timestamp
    timestamp="$(date +%Y%m%d%H%M%S)"
    local backup_path="$backup_dir/$(basename "$dest").bak_${timestamp}"
    mv "$dest" "$backup_path"
    echo "  백업 완료: $dest -> $backup_path"
  fi

  ln -sfn "$src" "$dest"
  echo "  연결 완료: $dest -> $src"
}

link_group() {
  local label="$1"
  shift

  echo "==> $label 연결 중"

  local pair src dest
  local conflicts=()
  for pair in "$@"; do
    IFS=$'\t' read -r src dest <<<"$pair"
    if needs_backup "$src" "$dest"; then
      conflicts+=("$dest")
    fi
  done

  # 반복 승인 방지를 위한 카테고리별 덮어쓰기 일괄 확인
  local overwrite=true
  if [ "${#conflicts[@]}" -gt 0 ]; then
    echo "  기존 파일 ${#conflicts[@]}개:"
    printf '    %s\n' "${conflicts[@]}"
    if ! confirm_overwrite; then
      overwrite=false
    fi
  fi

  for pair in "$@"; do
    IFS=$'\t' read -r src dest <<<"$pair"
    safe_link "$src" "$dest" "$overwrite"
  done
}

configure_statusline_setting() {
  local target_json="$1"
  local cmd_type="$2"
  local cmd_val="$3"

  mkdir -p "$(dirname "$target_json")"
  if [ ! -f "$target_json" ]; then
    echo "{}" > "$target_json"
  fi

  if command -v jq >/dev/null 2>&1; then
    local current_type current_cmd
    current_type="$(jq -r '.statusLine.type // empty' "$target_json" 2>/dev/null || true)"
    current_cmd="$(jq -r '.statusLine.command // empty' "$target_json" 2>/dev/null || true)"
    if [ "$current_type" = "$cmd_type" ] && [ "$current_cmd" = "$cmd_val" ]; then
      echo "  이미 설정됨: $target_json"
      return 0
    fi

    local tmp
    tmp="$(mktemp)"
    if ! jq --arg type "$cmd_type" --arg cmd "$cmd_val" \
      '.statusLine = {type: $type, command: $cmd}' "$target_json" > "$tmp"; then
      rm -f "$tmp"
      echo "  경고: $target_json 이 올바른 JSON이 아니어서 statusLine 설정을 건너뜁니다" >&2
      return 0
    fi
    mv "$tmp" "$target_json"
  elif command -v node >/dev/null 2>&1; then
    if ! node -e '
      const fs = require("fs");
      const p = process.argv[1];
      const d = JSON.parse(fs.readFileSync(p, "utf-8"));
      d.statusLine = { type: process.argv[2], command: process.argv[3] };
      fs.writeFileSync(p, JSON.stringify(d, null, 2) + "\n", "utf-8");
    ' "$target_json" "$cmd_type" "$cmd_val" 2>/dev/null; then
      echo "  경고: $target_json 이 올바른 JSON이 아니어서 statusLine 설정을 건너뜁니다" >&2
      return 0
    fi
  else
    echo "  경고: jq 또는 node를 찾을 수 없어 $target_json 의 statusLine 설정을 건너뜁니다" >&2
    return 0
  fi
  echo "  statusLine 설정 완료: $target_json"
}

configure_language_setting() {
  local target_json="$1"
  local language="$2"

  mkdir -p "$(dirname "$target_json")"
  if [ ! -f "$target_json" ]; then
    echo "{}" > "$target_json"
  fi

  if command -v jq >/dev/null 2>&1; then
    if [ "$(jq -r '.language // empty' "$target_json" 2>/dev/null || true)" = "$language" ]; then
      echo "  이미 설정됨: $target_json"
      return 0
    fi

    local tmp
    tmp="$(mktemp)"
    if ! jq --arg language "$language" '.language = $language' "$target_json" > "$tmp"; then
      rm -f "$tmp"
      echo "  경고: $target_json 이 올바른 JSON이 아니어서 language 설정을 건너뜁니다" >&2
      return 0
    fi
    mv "$tmp" "$target_json"
  elif command -v node >/dev/null 2>&1; then
    if ! node -e '
      const fs = require("fs");
      const p = process.argv[1];
      const d = JSON.parse(fs.readFileSync(p, "utf-8"));
      d.language = process.argv[2];
      fs.writeFileSync(p, JSON.stringify(d, null, 2) + "\n", "utf-8");
    ' "$target_json" "$language" 2>/dev/null; then
      echo "  경고: $target_json 이 올바른 JSON이 아니어서 language 설정을 건너뜁니다" >&2
      return 0
    fi
  else
    echo "  경고: jq 또는 node를 찾을 수 없어 $target_json 의 language 설정을 건너뜁니다" >&2
    return 0
  fi
  echo "  language 설정 완료: $target_json"
}

configure_allow_setting() {
  local target_json="$1"
  local rule="$2"

  mkdir -p "$(dirname "$target_json")"
  if [ ! -f "$target_json" ]; then
    echo "{}" > "$target_json"
  fi

  if command -v jq >/dev/null 2>&1; then
    if jq -e --arg rule "$rule" '(.permissions.allow // []) | index($rule)' "$target_json" >/dev/null 2>&1; then
      echo "  이미 설정됨: $target_json"
      return 0
    fi

    local tmp
    tmp="$(mktemp)"
    if ! jq --arg rule "$rule" '.permissions.allow = ((.permissions.allow // []) + [$rule])' "$target_json" > "$tmp"; then
      rm -f "$tmp"
      echo "  경고: $target_json 이 올바른 JSON이 아니어서 허용 목록 설정을 건너뜁니다" >&2
      return 0
    fi
    mv "$tmp" "$target_json"
  elif command -v node >/dev/null 2>&1; then
    if ! node -e '
      const fs = require("fs");
      const p = process.argv[1];
      const d = JSON.parse(fs.readFileSync(p, "utf-8"));
      d.permissions = d.permissions || {};
      d.permissions.allow = d.permissions.allow || [];
      if (!d.permissions.allow.includes(process.argv[2])) d.permissions.allow.push(process.argv[2]);
      fs.writeFileSync(p, JSON.stringify(d, null, 2) + "\n", "utf-8");
    ' "$target_json" "$rule" 2>/dev/null; then
      echo "  경고: $target_json 이 올바른 JSON이 아니어서 허용 목록 설정을 건너뜁니다" >&2
      return 0
    fi
  else
    echo "  경고: jq 또는 node를 찾을 수 없어 $target_json 의 허용 목록 설정을 건너뜁니다" >&2
    return 0
  fi
  echo "  허용 목록 설정 완료: $target_json"
}

configure_env_setting() {
  local target_json="$1"
  local name="$2"
  local value="$3"

  mkdir -p "$(dirname "$target_json")"
  if [ ! -f "$target_json" ]; then
    echo "{}" > "$target_json"
  fi

  if command -v jq >/dev/null 2>&1; then
    if [ "$(jq -r --arg name "$name" '.env[$name] // empty' "$target_json" 2>/dev/null || true)" = "$value" ]; then
      echo "  이미 설정됨: $target_json"
      return 0
    fi

    local tmp
    tmp="$(mktemp)"
    if ! jq --arg name "$name" --arg value "$value" '.env[$name] = $value' "$target_json" > "$tmp"; then
      rm -f "$tmp"
      echo "  경고: $target_json 이 올바른 JSON이 아니어서 env 설정을 건너뜁니다" >&2
      return 0
    fi
    mv "$tmp" "$target_json"
  elif command -v node >/dev/null 2>&1; then
    if ! node -e '
      const fs = require("fs");
      const p = process.argv[1];
      const d = JSON.parse(fs.readFileSync(p, "utf-8"));
      d.env = d.env || {};
      d.env[process.argv[2]] = process.argv[3];
      fs.writeFileSync(p, JSON.stringify(d, null, 2) + "\n", "utf-8");
    ' "$target_json" "$name" "$value" 2>/dev/null; then
      echo "  경고: $target_json 이 올바른 JSON이 아니어서 env 설정을 건너뜁니다" >&2
      return 0
    fi
  else
    echo "  경고: jq 또는 node를 찾을 수 없어 $target_json 의 env 설정을 건너뜁니다" >&2
    return 0
  fi
  echo "  env 설정 완료: $target_json"
}

# 여러 컴퓨터의 위임 사용 기록을 한 대시보드에서 보도록 logs를 구글 드라이브 앱 폴더에 연결
link_usage_logs() {
  local logs="$SCRIPT_DIR/logs" machine
  machine="$(scutil --get LocalHostName)"

  # 예전 한 파일 기록을 이 컴퓨터의 첫 달 파일로 이동 (usage.html의 FIRST_MONTH와 같은 달)
  if [ ! -L "$logs" ] && [ -f "$logs/delegate-usage.js" ]; then
    mkdir -p "$logs/$machine"
    cat "$logs/delegate-usage.js" >> "$logs/$machine/2026-12.js"
    rm "$logs/delegate-usage.js"
    echo "  예전 기록 이동: $logs/$machine/2026-12.js"
  fi

  local my_drive="" acct name
  # 내 드라이브 폴더 이름은 언어 설정에 따라 다름
  for acct in "$HOME"/Library/CloudStorage/GoogleDrive-*; do
    for name in "내 드라이브" "My Drive"; do
      if [ -d "$acct/$name" ]; then
        my_drive="$acct/$name"
        break 2
      fi
    done
  done
  if [ -z "$my_drive" ]; then
    echo "  건너뜀: 구글 드라이브 앱을 찾지 못해 이 컴퓨터에만 기록"
    return 0
  fi

  local target="$my_drive/claude-cli-setup/logs"
  if [ -L "$logs" ] && [ "$logs" -ef "$target" ]; then
    echo "  이미 연결됨: $logs"
    return 0
  fi
  mkdir -p "$target"

  if [ -d "$logs" ] && [ ! -L "$logs" ]; then
    if [ -d "$logs/$machine" ]; then
      # 드라이브에 같은 컴퓨터 이름 폴더가 있으면 덮어쓰지 않도록 멈춤
      if [ -e "$target/$machine" ]; then
        echo "  멈춤: 드라이브에 $machine 기록 폴더가 이미 있어 연결하지 않음 ($logs 확인 필요)" >&2
        return 1
      fi
      mv "$logs/$machine" "$target/$machine"
      # 대시보드가 바로 이 컴퓨터 기록을 읽도록 delegate.py와 같은 형식으로 컴퓨터 이름 등록
      local line="(window.machines = window.machines || []).push(\"$machine\");"
      grep -qxF "$line" "$target/machines.js" 2>/dev/null || echo "$line" >> "$target/machines.js"
    fi
    rm -f "$logs/machines.js" "$logs/.DS_Store"
    if ! rmdir "$logs" 2>/dev/null; then
      echo "  멈춤: $logs 에 다른 파일이 있어 연결하지 않음" >&2
      return 1
    fi
  fi

  ln -sfn "$target" "$logs"
  echo "  연결 완료: $logs -> $target"
}

if [ "$INSTALL_RULES" = true ]; then
  link_group "규칙" \
    "$SCRIPT_DIR/rules/RULES.md"$'\t'"$HOME/.claude/CLAUDE.md"

  echo "==> settings.json에 응답 언어 설정 등록 중"
  configure_language_setting "$HOME/.claude/settings.json" "korean"

  echo "==> settings.json에 할 일 목록 설정 등록 중"
  configure_env_setting "$HOME/.claude/settings.json" "CLAUDE_CODE_ENABLE_TODO_TOOLS" "1"
fi

if [ "$INSTALL_STATUSLINE" = true ]; then
  link_group "상태표시줄" \
    "$SCRIPT_DIR/statusline/claude-statusline.sh"$'\t'"$HOME/.claude/statusline.sh"

  echo "==> settings.json에 상태표시줄 설정 등록 중"
  configure_statusline_setting "$HOME/.claude/settings.json" "command" "bash $HOME/.claude/statusline.sh"
fi

if [ "$INSTALL_SKILLS" = true ]; then
  TARGET_SKILL_DIRS=(
    "$HOME/.claude/skills"
  )

  # 외부 스킬 보존을 위한 저장소 소유 끊어진 링크만 제거
  for target_dir in "${TARGET_SKILL_DIRS[@]}"; do
    for link in "$target_dir"/*; do
      [ -L "$link" ] && [ ! -e "$link" ] && [ "$(dirname "$(readlink "$link")")" -ef "$SCRIPT_DIR/skills" ] || continue
      rm "$link"
      echo "  삭제된 스킬 링크 제거: $link"
    done
  done

  skill_pairs=()
  for target_dir in "${TARGET_SKILL_DIRS[@]}"; do
    for skill_path in "$SCRIPT_DIR"/skills/*/; do
      [ -d "$skill_path" ] || continue
      skill_pairs+=("$skill_path"$'\t'"$target_dir/$(basename "$skill_path")")
    done
  done

  if [ "${#skill_pairs[@]}" -gt 0 ]; then
    link_group "스킬" "${skill_pairs[@]}"
  fi
fi

if [ "$INSTALL_SCRIPTS" = true ]; then
  link_group "스크립트" \
    "$SCRIPT_DIR/scripts/delegate.py"$'\t'"$HOME/.claude/scripts/delegate.py"

  echo "==> settings.json에 위임 스크립트 실행 허용 등록 중"
  configure_allow_setting "$HOME/.claude/settings.json" "Bash(~/.claude/scripts/delegate.py *)"

  echo "==> 위임 사용 기록 구글 드라이브 연결 중"
  link_usage_logs
fi
