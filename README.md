# ai-cli-setup

개인 AI 코딩 환경(Claude Code, AGY CLI, Codex)의 전역 규칙, 상태표시줄, 스킬 통합 보관 및 새 환경 배포용 저장소

## 구성

### 1. Rules (`rules/`)
AI 에이전트의 공통 행동 지침과 원칙을 단일 원본 파일로 관리

- 원본: `rules/RULES.md`
- 배포: `~/.claude/CLAUDE.md`, `~/.gemini/GEMINI.md`, `~/.codex/AGENTS.md`로 심볼릭 링크 연결
- Think Before Coding, Simplicity First, Surgical Changes, 한국어 응답 원칙 등 포함
- Claude Code 응답 언어: `~/.claude/settings.json`에 `"language": "korean"` 등록

### 2. Statusline (`statusline/`)
터미널 하단의 모델명, 5시간 및 주간 사용량, 초기화 시각 표시
Claude Code와 AGY CLI는 커스텀 스크립트 사용, Codex CLI는 내장 상태줄 사용

- AGY 원본: `statusline/agy-statusline.js`, 설치 경로: `~/.gemini/antigravity-cli/statusline.js`
- Claude 원본: `statusline/claude-statusline.sh`, 설치 경로: `~/.claude/statusline.sh`
  - 상태표시줄 갱신 시 RunCat Neo용 `~/.claude/runcat-usage.json` 생성
  - 모델, 컨텍스트 사용률, 5시간 및 7일 사용률과 초기화 시각 기록
- Codex CLI: 내장 상태줄에 모델과 추론 수준, 컨텍스트 사용량, 5시간 및 주간 한도, 권한 프로필(`permissions`), 승인 모드(`approval-mode`) 표시
  - 기존 `tui.status_line` 항목과 순서 보존 후 권한 및 승인 모드 추가, 잘못 등록한 `access` 제거, 비활성화 설정 유지
  - 설치 설정에 Python 3.11 이상 필요, 좌우 영역 분리 정렬 옵션 미지원
- `statusline/codex-runcat-hook.py`: Codex 턴 종료 시 `~/.codex/runcat-usage.json` 생성
  - 설치 시 `~/.codex/runcat-hook.py` 연결 및 `~/.codex/hooks.json`에 Stop hook 등록
  - 기존 Stop hook 보존, 동일 hook 중복 등록 방지

RunCat 연동 설정:

1. Claude용 `jq`, Codex용 Python 3 준비
2. `./install.sh --statusline-only` 실행
3. Claude Code와 Codex 재시작 후 각각 대화 한 번 완료
4. Codex hook 신뢰 요청 시 `/hooks`에서 확인
5. RunCat Neo 설정의 Metrics, Custom Metrics에서 `~/.claude/runcat-usage.json`과 `~/.codex/runcat-usage.json` 추가
6. 메뉴 막대 표시 시 Metrics Bar에서 각 소스 활성화

- 기존 Codex hook 파일 교체 거절 시 새 hook 등록 생략
- Claude JSON: 상태표시줄 갱신 시 제공된 지표 기록
- Codex JSON: 턴 종료 시 세션 기록 조회, 토큰 또는 한도 데이터 누락 시 기존 JSON 유지
- 최초 실행 시 데이터 누락에 따른 모델 단독 표시 가능
- 메뉴 막대: Claude는 5시간 사용률, Codex는 컨텍스트 사용률 표시
- 카드: 입력 데이터에 포함된 모델, 컨텍스트, 사용 한도 지표 표시

### 3. Skills (`skills/`)
- 각 스킬을 `~/.claude/skills`, `~/.gemini/config/skills`, `~/.codex/skills`에 연결
- CLI 전용 도구에 의존하는 스킬의 Codex 호환을 위한 추가 조정 가능성
- `comment-style`: 코드 주석을 개인 고유 스타일(한글, WHY 중심)로 작성
- `commit-message`: 커밋 메시지를 개인 고유 템플릿(`type: 한글 제목`)으로 초안 작성
- `quiz`: 작업 내용 이해도 확인용 4지선다 퀴즈 생성
- `eli5`: 주제를 "단계별 재생기" 형식의 인터랙티브 아티팩트로 시각화 (개념/구현 모드, 에디토리얼 SVG 다이어그램 연계)
- `diagram-design`: 39가지 시각 유형(아키텍처, 플로우차트, 시퀀스, ERD 등)의 에디토리얼 SVG 다이어그램 생성 (명시적 호출 시 작동, eli5의 다이어그램 레퍼런스로 활용)
- `docs-upload`: eli5 결과물 또는 HTML 시각화 문서를 docs 아카이브 서버에 업로드/등록
- `project-prompt`: 프로젝트 주제 기반 기본 세팅 프롬프트 생성
- `project-feedback`: 완료된 프로젝트 코드베이스를 정석 기준으로 진단해 부족한 점만 등급별로 지적하는 비판 리포트 작성
- `hyperui`: HyperUI(hyperui.dev) 스타일의 순수 HTML5 + Tailwind CSS 전용 컴포넌트 마크업 가이드 (React/JSX 배제, 시맨틱 HTML 우선)
- `afk`: 자리를 비우기 전 `/afk`로 호출하면 남은 작업을 코드로 확인해 모호한 점을 한 번에 질문하고, 부재 중 진행할 것과 복귀 후 확인할 것을 정리
- `grilling`: 계획, 결정, 아이디어를 설계 트리로 나눠 공통된 이해에 도달할 때까지 라운드 단위로 집요하게 질문
- `fable-review`: 작업(코드, 스크립트, 설정, 문서) 후 `/fable-review [범위]`로 호출하면 저렴한 모델 에이전트가 바뀐 파일 종류에 맞는 관점(기준 대조, 영향 범위, 주석, 테스트, 동작과 예외, 있으면 시안)으로 병렬 수집하고 Fable이 직접 검증해 최종 판단, 주석과 테스트 문제는 바로 수정하고 나머지는 항목마다 AskUserQuestion으로 질문 (Claude Code 전용)
- `team-work`: 여러 파일에 걸친 큰 작업을 `/team-work [작업]`으로 호출하면 머리 모델(시작할 때 Fable과 Opus 중 고름)이 담당 파일이 겹치지 않는 지시서로 나누고, 메인 세션이 저렴한 모델 에이전트(기본 sonnet, 판단은 opus)를 동시에 띄워 고친 뒤 머리 모델이 원래 요청과 대조해 최종 검수 (Claude Code 전용)
- `result-check`: AI로 만들거나 바꾼 결과물(코드, 문서, 번역, 데이터, 설정, 프롬프트 등)을 `/result-check [대상]`으로 호출하면 바꾸기 전과 후를 같은 방법으로 확인해, 원한 변경이 다 들어갔는지와 요청하지 않은 변경이 없는지를 항목별 표로 보고
- `mistake-response`: 실수를 지적받았을 때 `/mistake-response`로 호출하면 수정본만 내놓지 않고 실제 원인 설명과 재발 방지책을 먼저 제시해 검토받음
- `artifact-style`: 새 아티팩트 페이지를 고정 컴포넌트 라이브러리로 생성, 페이지 JSON을 `build.py`가 형식 검사 후 HTML로 변환 (문서형, 목록형, 맞는 컴포넌트가 없으면 라이브러리에 추가)


### 4. Scripts (`scripts/`)
토큰이 많이 드는 작업을 Max 플랜 사용량 대신 Claude API 월간 크레딧으로 처리하는 위임 스크립트

- 원본: `scripts/delegate.py`, 설치 경로: `~/.claude/scripts/delegate.py`
- 사용법: `delegate.py --task <유형> --prompt "<지시>" [--files <경로...>] [--out <저장 경로>] [--batch]`
- 작업 유형별 모델 고정, 실패나 낮은 품질에도 상위 모델 재시도 없음

| 유형 | 모델 | 용도 |
|---|---|---|
| `extract` | `claude-haiku-5-5` | 요약, 분류, 추출, 형식 변환 같은 단순 대량 처리 |
| `build` | `claude-opus-5-5` | 코드 생성, 데이터 분석, 글 작성, 대규모 리팩터링, 복잡한 시스템 설계 |
| `research` | `claude-fable-5-2` | 다단계 심층 분석, 분석부터 완성 문서까지 이어지는 작업 |

- `extract`: 요청당 프롬프트 10만 토큰 이하로 입력 분할 후 여러 번 호출 (초과 시 입력 요율 5배)
- `--batch`: Batch API 제출로 50% 할인, 완료까지 대기 (보통 1시간 이내, 최대 24시간)
- 실행에 [uv](https://docs.astral.sh/uv/) 필요, 첫 실행 시 `anthropic` SDK 자동 설치
- API 키: 저장소 루트의 `.env.example`을 `.env`로 복사 후 `CREDIT_API_KEY` 입력
  - `ANTHROPIC_API_KEY` 설정 금지 (설정 시 Claude Code 세션이 구독 대신 API 키로 인증)
- 위임 규칙: `rules/RULES.md`의 16번 항목 (Claude Code 전용)

---

## 설치 및 배포

```bash
git clone https://github.com/Aleph-Kim/ai-cli-setup.git
cd ai-cli-setup
./install.sh
```

### 안전 장치 (백업 및 확인)
`./install.sh` 실행 시 기존 일반 파일 또는 다른 설정에 대한 확인 절차:

1. 기존 파일 개수와 경로(`기존 파일 N개:`) 출력
2. `기존 파일을 백업하고 덮어쓰시겠습니까? [y/n]` 확인
3. `y` 입력 시 해당 CLI 홈의 `backup/`에 `{file}.bak_YYYYMMDDHHMMSS` 형식으로 백업 후 심볼릭 링크로 교체, `n` 입력 시 기존 설정 유지
4. 동일 원본을 가리키는 기존 링크의 `이미 연결됨` 처리

스킬 설치 시 저장소에서 삭제된 스킬의 끊어진 링크 자동 제거, 저장소 외부 링크 보존 (`삭제된 스킬 링크 제거: ...`)

### 옵션 플래그

```bash
# 질문 없이 즉시 자동 백업 후 심볼릭 링크 적용
./install.sh -y

# 특정 카테고리만 설치
./install.sh --rules-only       # 규칙(rules)만 배포
./install.sh --statusline-only  # 상태표시줄(statusline)만 배포
./install.sh --skills-only      # 스킬(skills)만 배포
./install.sh --scripts-only     # 위임 스크립트(scripts)만 배포
```

## 새로운 설정 또는 스킬 추가
- `rules/`: 전역 프롬프트 지침 추가 및 수정
- `statusline/`: 상태표시줄 포맷 또는 로직 수정
- `skills/`: 새 스킬 디렉토리(`SKILL.md` 포함) 추가 후 `./install.sh` 재실행
