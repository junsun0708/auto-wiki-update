# Auto Wiki Update

Slack `#daily-standup` 채널을 실시간 모니터링하여, 공유된 참고 자료(URL, 파일, 코드)를 자동으로 요약 정리하고 위키 문서로 저장하는 봇입니다.

## 동작 흐름

```
#daily-standup 메시지 수신
  → URL/파일/코드 참고자료 감지 (키워드: 참고, 공유, 링크, FYI 등)
    → 웹페이지 다운로드 & 텍스트 추출
      → Claude Code CLI로 한국어 요약
        → docs/YYYY-MM-DD_제목.md 자동 저장
          → docs/INDEX.md 자동 갱신
```

## 설치

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# .env에 SLACK_BOT_TOKEN, SLACK_APP_TOKEN 설정
```

## 실행

```bash
./scripts/start.sh
```

## 설정 (.env)

| 변수 | 설명 | 기본값 |
|---|---|---|
| `SLACK_BOT_TOKEN` | Slack Bot 토큰 | (필수) |
| `SLACK_APP_TOKEN` | Slack App 토큰 (Socket Mode) | (필수) |
| `STANDUP_CHANNEL` | 모니터링 대상 채널명 | `daily-standup` |
| `DOCS_DIR` | 위키 문서 저장 경로 | `./docs` |
| `DOWNLOADS_DIR` | 다운로드 파일 저장 경로 | `./downloads` |

- Claude API 키 불필요 (서버에 로그인된 Claude Code CLI 사용)

## 구조

```
auto-wiki-update/
├── app.py            # 메인 앱 (파이프라인 연결)
├── listener.py       # Slack 채널 실시간 모니터링
├── downloader.py     # URL/파일 다운로드 & 텍스트 추출
├── summarizer.py     # Claude Code CLI 기반 요약 & 저장
├── docs/             # 자동 생성된 위키 문서
│   └── INDEX.md      # 문서 목록 (자동 갱신)
├── downloads/        # 다운로드된 원본 파일
├── logs/             # 실행 로그
└── scripts/
    └── start.sh      # 실행 스크립트
```

## 감지 키워드

메시지에 다음 키워드 또는 URL/파일이 포함되면 참고 자료로 판단합니다:

`참고`, `공유`, `링크`, `자료`, `문서`, `가이드`, `튜토리얼`, `아티클`, `블로그`, `reference`, `guide`, `docs`, `FYI`, `TIL`, `알려드`, `배운`, `발견`
