"""자동 위키 업데이트 메인 애플리케이션.

Slack #daily-standup 채널의 참고자료를 감지하여
Claude Code CLI로 요약 후 docs/에 자동 저장합니다.
API 키 불필요 - 서버에 로그인된 Claude Code 사용.
"""

import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from listener import StandupListener
from downloader import ContentDownloader
from summarizer import WikiSummarizer

load_dotenv()


def setup_logging() -> logging.Logger:
    """콘솔 및 파일 로깅을 설정한다."""
    logger = logging.getLogger("auto_wiki")
    logger.setLevel(logging.DEBUG)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    file_handler = logging.FileHandler(log_dir / "auto-wiki.log", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


class AutoWikiApp:
    """데일리 스탠드업의 참고 자료를 감지하여 위키 문서를 자동 생성하는 앱."""

    def __init__(self):
        self.logger = setup_logging()

        # 디렉토리 설정
        docs_dir = os.getenv("DOCS_DIR", "./docs")
        downloads_dir = os.getenv("DOWNLOADS_DIR", "./downloads")
        standup_channel = os.getenv("STANDUP_CHANNEL", "daily-standup")
        slack_bot_token = os.environ.get("SLACK_BOT_TOKEN", "")

        # 컴포넌트 초기화 (토큰은 .env에서 각 모듈이 직접 로드)
        self.listener = StandupListener()
        self.downloader = ContentDownloader(
            downloads_dir=downloads_dir,
            slack_token=slack_bot_token,
        )
        self.summarizer = WikiSummarizer(docs_dir=docs_dir)

        self.logger.info("AutoWikiApp 초기화 완료 (채널: #%s, Claude Code CLI 사용)", standup_channel)

    def run(self):
        """애플리케이션을 시작한다."""
        self.listener.on_reference = self._on_reference
        self.logger.info("자동 위키 업데이트 봇을 시작합니다...")
        self.listener.start()

    def _on_reference(self, message_data: dict):
        """참고 자료 감지 콜백."""
        message_preview = message_data.get("text", "")[:80]
        self.logger.info("참고 자료 감지: %s", message_preview)

        try:
            # 1. URL 다운로드
            downloaded_contents = []
            for url in message_data.get("urls", []):
                content = self.downloader.download_url(url)
                if content:
                    downloaded_contents.append(content)
            self.logger.info("URL %d건 다운로드 완료", len(downloaded_contents))

            # 2. Slack 파일 다운로드
            for file_info in message_data.get("files", []):
                content = self.downloader.download_slack_file(file_info)
                if content:
                    downloaded_contents.append(content)

            # 3. 요약 및 저장
            reference_data = {
                "message_text": message_data.get("text", ""),
                "urls": message_data.get("urls", []),
                "downloaded_contents": downloaded_contents,
                "code_blocks": message_data.get("code_blocks", []),
                "user": message_data.get("user", "unknown"),
                "timestamp": message_data.get("timestamp", ""),
            }

            file_path = self.summarizer.summarize_and_save(reference_data)
            if file_path:
                self.logger.info("위키 문서 저장 완료: %s", file_path)
            else:
                self.logger.warning("요약 저장 실패")

        except Exception:
            self.logger.exception("참고 자료 처리 중 오류 발생")


if __name__ == "__main__":
    app = AutoWikiApp()
    app.run()
