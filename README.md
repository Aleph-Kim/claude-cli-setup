# claude-cli-setup

개인 Claude Code 환경의 전역 규칙, 상태표시줄, 스킬 통합 보관 및 새 환경 배포용 저장소

## 구성

### 1. Rules (`rules/`)
AI 에이전트의 공통 행동 지침과 원칙을 단일 원본 파일로 관리

- 원본: `rules/RULES.md`
- 배포: `~/.claude/CLAUDE.md`로 심볼릭 링크 연결
- Think Before Coding, Simplicity First, Surgical Changes, 한국어 응답 원칙 등 포함
- Claude Code 응답 언어: `~/.claude/settings.json`에 `"language": "korean"` 등록
- 할 일 목록: `~/.claude/settings.json`의 `env`에 `"CLAUDE_CODE_ENABLE_TODO_TOOLS": "1"` 등록 (여러 단계 작업의 진행 상황을 체크리스트로 표시)

### 2. Statusline (`statusline/`)
터미널 하단의 모델명, 5시간 및 주간 사용량, 초기화 시각 표시

- 원본: `statusline/claude-statusline.sh`, 설치 경로: `~/.claude/statusline.sh`
  - 상태표시줄 갱신 시 RunCat Neo용 `~/.claude/runcat-usage.json` 생성
  - 모델, 컨텍스트 사용률, 5시간 및 7일 사용률과 초기화 시각 기록

RunCat 연동 설정:

1. `jq` 준비
2. `./install.sh --statusline-only` 실행
3. Claude Code 재시작 후 대화 한 번 완료
4. RunCat Neo 설정의 Metrics, Custom Metrics에서 `~/.claude/runcat-usage.json` 추가
5. 메뉴 막대 표시 시 Metrics Bar에서 소스 활성화

- 최초 실행 시 데이터 누락에 따른 모델 단독 표시 가능
- 메뉴 막대: 5시간 사용률 표시
- 카드: 입력 데이터에 포함된 모델, 컨텍스트, 사용 한도 지표 표시

### 3. Skills (`skills/`)
- 각 스킬을 `~/.claude/skills`에 연결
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
- `fable-review`: 작업(코드, 스크립트, 설정, 문서) 후 `/fable-review [범위]`로 호출하면 저렴한 모델 에이전트가 바뀐 파일 종류에 맞는 관점(기준 대조, 영향 범위, 주석, 테스트, 동작과 예외, 있으면 시안)으로 병렬 수집하고 Fable이 직접 검증해 최종 판단, 주석과 테스트 문제는 바로 수정하고 나머지는 항목마다 AskUserQuestion으로 질문
- `team-work`: 여러 파일에 걸친 큰 작업을 `/team-work [작업]`으로 호출하면 머리 모델(시작할 때 Fable과 Opus 중 고름)이 담당 파일이 겹치지 않는 지시서로 나누고, 메인 세션이 저렴한 모델 에이전트(기본 sonnet, 판단은 opus)를 동시에 띄워 고친 뒤 머리 모델이 원래 요청과 대조해 최종 검수
- `result-check`: AI로 만들거나 바꾼 결과물(코드, 문서, 번역, 데이터, 설정, 프롬프트 등)을 `/result-check [대상]`으로 호출하면 바꾸기 전과 후를 같은 방법으로 확인해, 원한 변경이 다 들어갔는지와 요청하지 않은 변경이 없는지를 항목별 표로 보고
- `mistake-response`: 실수를 지적받았을 때 `/mistake-response`로 호출하면 수정본만 내놓지 않고 실제 원인 설명과 재발 방지책을 먼저 제시해 검토받음
- `artifact-style`: `/artifact-style`로 호출하거나 이 스킬을 직접 지목했을 때만 아티팩트 페이지를 고정 컴포넌트 라이브러리로 생성, 페이지 JSON을 `build.py`가 형식 검사 후 HTML로 변환 (문서형, 목록형, 맞는 컴포넌트가 없으면 라이브러리에 추가)


### 4. Scripts (`scripts/`)
토큰이 많이 드는 작업을 Max 플랜 사용량 대신 Claude API 월간 크레딧으로 처리하는 위임 스크립트

- 원본: `scripts/delegate.py`, 설치 경로: `~/.claude/scripts/delegate.py`
- 사용법: `delegate.py --task <유형> --prompt "<지시>" [--files <경로...>] [--out <저장 경로>] [--web] [--batch]`
- 켜고 끄기: 터미널에서 저장소 폴더로 이동 후 `./scripts/delegate.py --off`로 이 컴퓨터에서 끄고 `./scripts/delegate.py --on`으로 다시 켜기
  - 꺼져 있으면 API를 부르지 않고 바로 멈추고 세션이 직접 처리 (비용과 사용 기록 없음)
  - 꺼짐 표시는 저장소 루트의 `.delegate-off` 파일 (git 제외, 다른 컴퓨터는 영향 없음)
- 작업 유형별 모델 고정, 실패나 낮은 품질에도 상위 모델 재시도 없음

| 유형 | 모델 | 용도 |
|---|---|---|
| `extract` | `claude-haiku-5-5` | 요약, 분류, 추출, 형식 변환 같은 단순 대량 처리 |
| `build` | `claude-opus-5-5` | 코드 생성, 데이터 분석, 글 작성, 대규모 리팩터링, 복잡한 시스템 설계 |
| `research` | `claude-opus-5-5` | 다단계 심층 분석, 분석부터 완성 문서까지 이어지는 작업 |

- `extract`: 요청당 프롬프트 10만 토큰 이하로 입력 분할 후 여러 번 호출 (초과 시 입력 요율 5배)
- 이미지 파일(png, jpg, gif, webp)도 `--files`로 전달 가능, 긴 변이 2576px(모델이 처리하는 최대 크기)을 넘으면 줄여서 전송, `extract`는 토큰 한도에 맞춰 이미지를 나눠 호출하고 같이 넘긴 글자 파일은 묶음마다 함께 전달
- `--web`: 프롬프트와 파일 속 URL, 읽은 페이지의 링크를 API가 직접 읽기 (웹 검색은 검색당 추가 요금이라 제외, 토큰 비용만 발생)
- `--batch`: Batch API 제출로 50% 할인, 완료까지 대기 (보통 1시간 이내, 최대 24시간)
- 실행에 [uv](https://docs.astral.sh/uv/) 필요, 첫 실행 시 `anthropic` SDK 자동 설치
- 설치 시 `~/.claude/settings.json` 허용 목록에 `delegate.py` 실행 등록 (승인 창 없이 실행, 기존 목록 보존)
- API 키: 저장소 루트의 `.env.example`을 `.env`로 복사 후 `CREDIT_API_KEY` 입력 (docs-upload를 쓰면 `DOCS_URL`, `DOCS_PASSWORD`도 입력)
  - `ANTHROPIC_API_KEY` 설정 금지 (설정 시 Claude Code 세션이 구독 대신 API 키로 인증)
- 사용 기록: 실행마다 유형, 토큰 수, 웹 읽기 횟수, 예상 비용, 걸린 시간, 오류를 `logs/<컴퓨터 이름>/<연-월>.js`에 한 줄씩, 지시문과 결과 전문, 첨부 파일 경로를 `logs/<컴퓨터 이름>/<연-월>/<기록 id>.js`에 기록마다 저장 (git 제외)
  - 구글 드라이브 연결: 설치 시 `logs`를 구글 드라이브 앱의 `내 드라이브/claude-cli-setup/logs`를 가리키는 링크로 바꿔 여러 컴퓨터의 기록을 한 대시보드에서 확인 (드라이브 앱이 없으면 이 컴퓨터에만 저장)
  - 컴퓨터마다 다른 파일에 써서 두 컴퓨터가 같은 파일을 고치는 충돌 없음, 긴 지시문과 결과는 기록마다 따로 두어 드라이브 앱이 고칠 때마다 다시 올리는 월별 파일을 작게 유지
  - 대시보드: `scripts/usage.html`을 브라우저로 열기 (열 때마다 기록 파일을 읽어 표시, 기록은 HTML에 미포함)
    - 기간, 종류, 상태, 컴퓨터로 거르기와 지시문, 결과, 실패 이유 검색 (고른 조건을 요약, 그래프, 목록에 함께 적용)
    - 잔디나 요일과 시간 칸을 눌러 그 기록만 보기, 목록 정렬과 50건씩 더 보기
    - 지시문과 결과는 목록에 보이는 기록과 검색할 때만 불러옴
  - 비용은 토큰 수와 요금표(`delegate.py`의 `PRICES`)로 계산한 추정값, 실제 청구액은 Console에서 확인 (`--batch` 대기 중 중단하면 결과를 받지 못해 비용 0으로 기록)
  - 아낀 돈: 같은 토큰을 세션 모델(Opus 5.5)이 직접 처리했다면 들었을 API 요금(`usage.html`의 `SESSION_PRICE`)에서 쓴 돈을 뺀 추정값
- 위임 규칙: `rules/RULES.md`의 16번 항목

---

## 설치 및 배포

```bash
git clone https://github.com/Aleph-Kim/claude-cli-setup.git
cd claude-cli-setup
./install.sh
```

### 안전 장치 (백업 및 확인)
`./install.sh` 실행 시 기존 일반 파일 또는 다른 설정에 대한 확인 절차:

1. 기존 파일 개수와 경로(`기존 파일 N개:`) 출력
2. `기존 파일을 백업하고 덮어쓰시겠습니까? [y/n]` 확인
3. `y` 입력 시 `~/.claude/backup/`에 `{file}.bak_YYYYMMDDHHMMSS` 형식으로 백업 후 심볼릭 링크로 교체, `n` 입력 시 기존 설정 유지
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
