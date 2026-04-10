"""Content downloader module for auto-wiki-update.

Downloads web pages, PDFs, images, and Slack file attachments,
extracting readable text content where possible.
"""

import logging
import os
import re
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class ContentDownloader:
    """Downloads and extracts content from URLs and Slack file attachments."""

    DEFAULT_HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
    }

    PDF_EXTENSIONS = {".pdf"}
    IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".svg", ".webp"}
    TEXT_EXTENSIONS = {
        ".txt", ".md", ".csv", ".json", ".xml", ".yaml", ".yml",
        ".py", ".js", ".ts", ".html", ".css", ".sh", ".go", ".rs",
        ".java", ".c", ".cpp", ".h", ".rb", ".php", ".sql", ".toml",
        ".ini", ".cfg", ".conf", ".log",
    }

    def __init__(self, downloads_dir: str = "./downloads", slack_token: str | None = None):
        self.downloads_dir = Path(downloads_dir)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        self.slack_token = slack_token
        self.session = requests.Session()
        self.session.headers.update(self.DEFAULT_HEADERS)
        logger.info("ContentDownloader initialized (downloads_dir=%s)", self.downloads_dir)

    def download_url(self, url: str) -> dict | None:
        """Download content from a URL.

        Args:
            url: The URL to download.

        Returns:
            Dict with keys: type, title, content, file_path, url.
            None on failure.
        """
        try:
            logger.info("Downloading URL: %s", url)
            response = self.session.get(url, timeout=30, allow_redirects=True)
            response.raise_for_status()

            content_type = response.headers.get("Content-Type", "").lower()
            parsed = urlparse(url)
            ext = Path(parsed.path).suffix.lower()

            # PDF
            if "application/pdf" in content_type or ext in self.PDF_EXTENSIONS:
                return self._save_binary_file(url, response.content, ext or ".pdf", "pdf")

            # Image
            if content_type.startswith("image/") or ext in self.IMAGE_EXTENSIONS:
                return self._save_binary_file(url, response.content, ext or ".bin", "image")

            # HTML / web page
            if "text/html" in content_type or "application/xhtml" in content_type:
                return self._process_html(url, response.text)

            # Other file types - save as generic file
            return self._save_binary_file(url, response.content, ext or ".bin", "file")

        except requests.RequestException as e:
            logger.error("Failed to download URL %s: %s", url, e)
            return None
        except Exception as e:
            logger.error("Unexpected error downloading %s: %s", url, e)
            return None

    def download_slack_file(self, file_info: dict) -> dict | None:
        """Download a Slack file attachment.

        Args:
            file_info: Slack file info dict with keys like
                       'url_private_download', 'name', 'mimetype', etc.

        Returns:
            Dict with keys: type, title, content, file_path, url.
            None on failure.
        """
        if not self.slack_token:
            logger.error("No Slack token configured for file downloads")
            return None

        download_url = file_info.get("url_private_download") or file_info.get("url_private")
        if not download_url:
            logger.error("No download URL in file_info: %s", file_info)
            return None

        filename = file_info.get("name", "unknown_file")
        mimetype = file_info.get("mimetype", "")

        try:
            logger.info("Downloading Slack file: %s", filename)
            headers = {"Authorization": f"Bearer {self.slack_token}"}
            response = requests.get(download_url, headers=headers, timeout=30)
            response.raise_for_status()

            file_path = self.downloads_dir / filename
            file_path.write_bytes(response.content)
            logger.info("Saved Slack file to %s", file_path)

            ext = Path(filename).suffix.lower()
            content = ""

            # Try to read text content for text-based files
            if ext in self.TEXT_EXTENSIONS or mimetype.startswith("text/"):
                try:
                    content = response.content.decode("utf-8", errors="replace")
                    content = content[:10000]
                except Exception:
                    content = ""

            # Determine file type
            if ext in self.PDF_EXTENSIONS or "pdf" in mimetype:
                file_type = "pdf"
            elif ext in self.IMAGE_EXTENSIONS or mimetype.startswith("image/"):
                file_type = "image"
            elif ext in self.TEXT_EXTENSIONS or mimetype.startswith("text/"):
                file_type = "file"
            else:
                file_type = "file"

            return {
                "type": file_type,
                "title": file_info.get("title", filename),
                "content": content,
                "file_path": str(file_path),
                "url": download_url,
            }

        except requests.RequestException as e:
            logger.error("Failed to download Slack file %s: %s", filename, e)
            return None
        except Exception as e:
            logger.error("Unexpected error downloading Slack file %s: %s", filename, e)
            return None

    def extract_page_content(self, html: str) -> str:
        """Clean HTML to readable text.

        Removes script, style, nav, footer, aside, header tags,
        then extracts and cleans up remaining text content.

        Args:
            html: Raw HTML string.

        Returns:
            Cleaned text content, limited to 10000 characters.
        """
        soup = BeautifulSoup(html, "html.parser")

        # Remove unwanted tags
        for tag_name in ["script", "style", "nav", "footer", "aside", "header", "noscript"]:
            for tag in soup.find_all(tag_name):
                tag.decompose()

        # Remove common ad/sidebar elements by class or id
        for attr in ["class", "id"]:
            for pattern in ["sidebar", "advertisement", "ads", "cookie", "popup", "modal", "banner"]:
                for tag in soup.find_all(attrs={attr: re.compile(pattern, re.IGNORECASE)}):
                    tag.decompose()

        # Get text
        text = soup.get_text(separator="\n")

        # Clean up whitespace
        lines = []
        for line in text.splitlines():
            stripped = line.strip()
            if stripped:
                lines.append(stripped)
        text = "\n".join(lines)

        # Limit length
        if len(text) > 10000:
            text = text[:10000] + "\n...(truncated)"

        return text

    def _process_html(self, url: str, html: str) -> dict:
        """Process an HTML page and extract content."""
        soup = BeautifulSoup(html, "html.parser")

        # Extract title
        title = ""
        if soup.title and soup.title.string:
            title = soup.title.string.strip()

        # Extract main content
        content = self.extract_page_content(html)

        return {
            "type": "webpage",
            "title": title,
            "content": content,
            "file_path": None,
            "url": url,
        }

    def _save_binary_file(self, url: str, data: bytes, ext: str, file_type: str) -> dict:
        """Save binary content to a file."""
        parsed = urlparse(url)
        filename = Path(parsed.path).name
        if not filename or filename == "/":
            filename = f"download_{hash(url) % 100000}{ext}"

        file_path = self.downloads_dir / filename
        file_path.write_bytes(data)
        logger.info("Saved %s file to %s", file_type, file_path)

        return {
            "type": file_type,
            "title": filename,
            "content": "",
            "file_path": str(file_path),
            "url": url,
        }
