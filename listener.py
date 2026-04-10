"""Slack #daily-standup 채널 리스너 모듈.

실시간으로 메시지를 모니터링하고 유용한 레퍼런스/지식을 감지합니다.
"""

import logging
import os
import re
from typing import Callable, Optional

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

logger = logging.getLogger(__name__)

# 레퍼런스 감지용 키워드
REFERENCE_KEYWORDS = [
    "참고", "공유", "링크", "자료", "문서", "가이드", "튜토리얼",
    "아티클", "블로그", "reference", "guide", "docs", "fyi", "til",
    "알려드", "배운", "발견",
]

# URL 추출 정규식
URL_PATTERN = re.compile(r"https?://[^\s<>\"'`\])|]+")

# 코드 블록 추출 정규식
CODE_BLOCK_PATTERN = re.compile(r"```(?:\w*\n)?(.*?)```", re.DOTALL)


class StandupListener:
    """Slack #daily-standup 채널을 모니터링하는 리스너.

    메시지에서 URL, 파일 첨부, 코드 스니펫, 키워드 등을 감지하고
    레퍼런스가 발견되면 콜백을 호출합니다.
    """

    def __init__(self, on_reference: Optional[Callable[[dict], None]] = None):
        """리스너를 초기화합니다.

        Args:
            on_reference: 레퍼런스 감지 시 호출할 콜백 함수.
                          dict 형태의 message_data를 인자로 받습니다.
        """
        load_dotenv()

        self.bot_token = os.environ.get("SLACK_BOT_TOKEN")
        self.app_token = os.environ.get("SLACK_APP_TOKEN")
        self.standup_channel = os.environ.get("STANDUP_CHANNEL", "daily-standup")
        self.on_reference = on_reference

        if not self.bot_token:
            raise ValueError("SLACK_BOT_TOKEN 환경변수가 설정되지 않았습니다.")
        if not self.app_token:
            raise ValueError("SLACK_APP_TOKEN 환경변수가 설정되지 않았습니다.")

        self.app = App(token=self.bot_token)
        self._handler: Optional[SocketModeHandler] = None
        self._channel_id: Optional[str] = None

        self._register_handlers()
        self._resolve_channel_id()

        logger.info(
            "StandupListener 초기화 완료 (채널: #%s, id: %s)",
            self.standup_channel,
            self._channel_id,
        )

    def _resolve_channel_id(self) -> None:
        """채널명으로부터 채널 ID를 조회합니다."""
        try:
            result = self.app.client.conversations_list(
                types="public_channel,private_channel", limit=1000
            )
            for channel in result.get("channels", []):
                if channel["name"] == self.standup_channel:
                    self._channel_id = channel["id"]
                    return
            logger.warning(
                "채널 #%s 를 찾을 수 없습니다. 채널명이 정확한지 확인하세요.",
                self.standup_channel,
            )
        except Exception:
            logger.exception("채널 목록 조회 실패")

    def _register_handlers(self) -> None:
        """Slack 이벤트 핸들러를 등록합니다."""

        @self.app.event("message")
        def handle_message(event: dict, say) -> None:  # noqa: ARG001
            self._process_message(event)

    def _process_message(self, event: dict) -> None:
        """수신된 메시지를 처리합니다."""
        # 대상 채널 필터링
        channel = event.get("channel", "")
        if self._channel_id and channel != self._channel_id:
            return

        # 봇 메시지, 서브타입(편집/삭제 등) 무시
        if event.get("subtype") in ("bot_message", "message_changed", "message_deleted"):
            return

        text = event.get("text", "")
        user = event.get("user", "")
        timestamp = event.get("ts", "")

        urls = self._extract_urls(text)
        code_blocks = self._extract_code_blocks(text)
        files = self._extract_files(event)
        has_keywords = self._has_reference_keywords(text)

        # 레퍼런스 감지 여부 판단
        if not (urls or files or code_blocks or has_keywords):
            logger.debug("레퍼런스 없음, 무시: ts=%s", timestamp)
            return

        message_data = {
            "text": text,
            "urls": urls,
            "files": files,
            "code_blocks": code_blocks,
            "user": user,
            "timestamp": timestamp,
            "channel": channel,
        }

        logger.info(
            "레퍼런스 감지: user=%s, urls=%d, files=%d, code_blocks=%d",
            user,
            len(urls),
            len(files),
            len(code_blocks),
        )

        if self.on_reference:
            try:
                self.on_reference(message_data)
            except Exception:
                logger.exception("on_reference 콜백 실행 중 오류")

    @staticmethod
    def _extract_urls(text: str) -> list[str]:
        """텍스트에서 URL을 추출합니다."""
        # Slack은 URL을 <url|label> 형태로 감싸기도 함
        slack_urls = re.findall(r"<(https?://[^|>]+)(?:\|[^>]*)?>", text)
        plain_urls = URL_PATTERN.findall(text)
        # 중복 제거, 순서 유지
        seen: set[str] = set()
        urls: list[str] = []
        for url in slack_urls + plain_urls:
            cleaned = url.rstrip(".,;:!?)>")
            if cleaned not in seen:
                seen.add(cleaned)
                urls.append(cleaned)
        return urls

    @staticmethod
    def _extract_code_blocks(text: str) -> list[str]:
        """텍스트에서 코드 블록(``` 사이)을 추출합니다."""
        blocks = CODE_BLOCK_PATTERN.findall(text)
        return [block.strip() for block in blocks if block.strip()]

    @staticmethod
    def _extract_files(event: dict) -> list[dict]:
        """이벤트에서 Slack 파일 정보를 추출합니다."""
        files_info: list[dict] = []
        for f in event.get("files", []):
            files_info.append({
                "name": f.get("name", ""),
                "url_private": f.get("url_private", ""),
                "mimetype": f.get("mimetype", ""),
            })
        return files_info

    @staticmethod
    def _has_reference_keywords(text: str) -> bool:
        """텍스트에 레퍼런스 관련 키워드가 포함되어 있는지 확인합니다."""
        text_lower = text.lower()
        return any(kw in text_lower for kw in REFERENCE_KEYWORDS)

    def start(self) -> None:
        """리스너를 시작합니다 (SocketMode로 실시간 수신)."""
        logger.info("StandupListener 시작 (채널: #%s)", self.standup_channel)
        self._handler = SocketModeHandler(self.app, self.app_token)
        try:
            self._handler.start()
        except KeyboardInterrupt:
            logger.info("키보드 인터럽트로 종료")
            self.stop()
        except Exception:
            logger.exception("SocketModeHandler 실행 중 오류, 재연결 시도")
            raise

    def stop(self) -> None:
        """리스너를 중지합니다."""
        logger.info("StandupListener 중지")
        if self._handler:
            try:
                self._handler.close()
            except Exception:
                logger.exception("핸들러 종료 중 오류")
            self._handler = None


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    def _default_callback(data: dict) -> None:
        logger.info("=== 레퍼런스 감지 ===")
        logger.info("사용자: %s", data["user"])
        logger.info("텍스트: %s", data["text"][:200])
        if data["urls"]:
            logger.info("URL: %s", data["urls"])
        if data["files"]:
            logger.info("파일: %s", [f["name"] for f in data["files"]])
        if data["code_blocks"]:
            logger.info("코드 블록: %d개", len(data["code_blocks"]))

    listener = StandupListener(on_reference=_default_callback)
    listener.start()
