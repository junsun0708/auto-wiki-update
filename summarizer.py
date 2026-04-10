"""Claude Code CLI 기반 요약 모듈.

서버에 로그인된 Claude Code를 사용하여 API 키 없이 요약합니다.
"""

import logging
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


class WikiSummarizer:
    """Claude Code CLI로 참고자료를 요약하고 위키 문서로 저장한다."""

    def __init__(self, docs_dir: str = "./docs"):
        self.docs_dir = Path(docs_dir)
        self.docs_dir.mkdir(parents=True, exist_ok=True)
        logger.info("WikiSummarizer 초기화 (docs_dir=%s, Claude Code CLI 사용)", self.docs_dir)

    def summarize_and_save(self, reference_data: dict) -> str | None:
        """참고자료를 요약하여 마크다운 문서로 저장한다."""
        message_text = reference_data.get("message_text", "")
        downloaded_contents = reference_data.get("downloaded_contents", [])
        code_blocks = reference_data.get("code_blocks", [])
        urls = reference_data.get("urls", [])
        user = reference_data.get("user", "unknown")
        timestamp = reference_data.get("timestamp", "")

        # 참고자료 섹션 구성
        ref_parts = []
        for i, item in enumerate(downloaded_contents, 1):
            if item is None:
                continue
            part = f"### 자료 {i}: {item.get('title', 'Untitled')}\n"
            part += f"- URL: {item.get('url', 'N/A')}\n"
            part += f"- 유형: {item.get('type', 'unknown')}\n"
            if item.get("content"):
                part += f"\n{item['content'][:5000]}\n"
            ref_parts.append(part)
        ref_section = "\n".join(ref_parts) if ref_parts else "(없음)"

        # 코드 블록 섹션
        if code_blocks:
            code_section = "\n".join(f"```\n{block}\n```" for block in code_blocks)
        else:
            code_section = "(없음)"

        prompt = (
            "다음은 팀 daily-standup에서 공유된 참고 자료입니다. "
            "이 내용을 분석하고 팀이 참고할 수 있도록 한국어로 요약 정리해주세요.\n\n"
            f"## 공유 메시지\n{message_text}\n\n"
            f"## 참고 자료 내용\n{ref_section}\n\n"
            f"## 코드 스니펫\n{code_section}\n\n"
            "다음 형식으로 정리해주세요:\n"
            "1. 제목 (한줄 요약)\n"
            "2. 핵심 내용 (bullet points)\n"
            "3. 활용 방안 (우리 팀에 어떻게 적용할 수 있는지)\n"
            "4. 원본 링크"
        )

        try:
            logger.info("Claude Code CLI로 요약 요청 중...")
            result = subprocess.run(
                ["claude", "-p", prompt, "--output-format", "text"],
                capture_output=True,
                text=True,
                timeout=120,
            )

            if result.returncode != 0:
                logger.error("Claude Code CLI 오류: %s", result.stderr)
                return None

            summary_text = result.stdout.strip()
            if not summary_text:
                logger.error("Claude Code CLI 응답이 비어있음")
                return None

            logger.info("Claude Code CLI 요약 완료 (%d chars)", len(summary_text))

        except subprocess.TimeoutExpired:
            logger.error("Claude Code CLI 타임아웃 (120초)")
            return None
        except FileNotFoundError:
            logger.error("claude 명령어를 찾을 수 없습니다. Claude Code가 설치되어 있는지 확인하세요.")
            return None
        except Exception as e:
            logger.error("요약 중 예상치 못한 오류: %s", e)
            return None

        # 제목 추출
        title = self._extract_title(summary_text)

        # 날짜 결정
        if timestamp:
            try:
                date_str = datetime.fromtimestamp(float(timestamp)).strftime("%Y-%m-%d")
            except (ValueError, OSError):
                date_str = datetime.now().strftime("%Y-%m-%d")
        else:
            date_str = datetime.now().strftime("%Y-%m-%d")

        # frontmatter 구성
        url_list = "\n".join(f"  - {u}" for u in urls)
        frontmatter = (
            "---\n"
            f"date: {date_str}\n"
            f"source_user: {user}\n"
            f"source_channel: daily-standup\n"
            f"urls:\n{url_list}\n"
            "---\n\n"
        )

        # 문서 저장
        doc_content = frontmatter + summary_text + "\n"
        if urls and "원본 링크" not in summary_text[-500:]:
            doc_content += "\n## 원본 링크\n" + "\n".join(f"- {u}" for u in urls) + "\n"

        filename = self._generate_filename(title, date_str)
        file_path = self.docs_dir / filename
        file_path.write_text(doc_content, encoding="utf-8")
        logger.info("위키 문서 저장: %s", file_path)

        self._update_index()
        return str(file_path)

    def _extract_title(self, summary_text: str) -> str:
        """요약 텍스트에서 제목을 추출한다."""
        for line in summary_text.strip().splitlines():
            line = line.strip()
            if line.startswith("#"):
                title = re.sub(r"^#+\s*", "", line)
                title = re.sub(r"^\d+\.\s*", "", title)
                if title:
                    return title
            match = re.match(r"(?:\d+\.\s*)?(?:제목\s*[:：]\s*)?(.+)", line)
            if match and len(match.group(1).strip()) > 2:
                return match.group(1).strip()
        return "Untitled"

    def _generate_filename(self, title: str, date: str) -> str:
        """안전한 파일명을 생성한다."""
        sanitized = re.sub(r"[^\w\s가-힣-]", "", title)
        sanitized = re.sub(r"\s+", "_", sanitized.strip())[:60]
        return f"{date}_{sanitized or 'untitled'}.md"

    def _update_index(self) -> None:
        """docs/INDEX.md를 갱신한다."""
        try:
            docs = []
            for md_file in self.docs_dir.glob("*.md"):
                if md_file.name == "INDEX.md":
                    continue
                content = md_file.read_text(encoding="utf-8")
                date = user = ""
                title = md_file.stem

                if content.startswith("---"):
                    parts = content.split("---", 2)
                    if len(parts) >= 3:
                        for line in parts[1].strip().splitlines():
                            if line.startswith("date:"):
                                date = line.split(":", 1)[1].strip()
                            elif line.startswith("source_user:"):
                                user = line.split(":", 1)[1].strip()
                        for body_line in parts[2].strip().splitlines():
                            body_line = body_line.strip()
                            if body_line.startswith("#"):
                                title = re.sub(r"^#+\s*\d*\.?\s*", "", body_line)
                                break
                            elif body_line:
                                title = body_line[:80]
                                break

                docs.append({"date": date, "title": title, "filename": md_file.name, "user": user})

            docs.sort(key=lambda d: d["date"], reverse=True)

            lines = ["# Wiki Index\n"]
            for doc in docs:
                line = f"- [{doc['date']}] [{doc['title']}]({doc['filename']})"
                if doc["user"]:
                    line += f" - 공유자: {doc['user']}"
                lines.append(line)

            (self.docs_dir / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
            logger.info("INDEX.md 갱신 완료 (%d건)", len(docs))
        except Exception as e:
            logger.error("INDEX.md 갱신 실패: %s", e)
