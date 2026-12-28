import hashlib
from datetime import datetime
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

from app.core.config import Config
from app.llm.embeddings import embed
from app.storage.memory import diff_reports
from app.core.pool import get_pool


def generate_pdf(title: str, content: str) -> bytes:
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 50

    def write(text: str, font: str, size: int) -> None:
        nonlocal y
        for line in simpleSplit(text, font, size, width - 100) or [""]:
            if y < 60:
                c.showPage()
                y = height - 50
            c.setFont(font, size)  # showPage() resets the font
            c.drawString(50, y, line)
            y -= size + 4

    write(title, "Helvetica-Bold", 16)
    y -= 10
    for line in content.split("\n"):
        write(line, "Helvetica", 10)
    c.save()
    return buffer.getvalue()


def generate_json_report(topic: str, report: str, report_id: str, created_at: datetime) -> dict:
    return {
        "report_id": report_id,
        "topic": topic,
        "report": report,
        "created_at": created_at.isoformat(),
        "word_count": len(report.split()),
        "checksum": hashlib.md5(report.encode(), usedforsecurity=False).hexdigest(),
    }


async def get_report_diff(config: Config, topic: str) -> str | None:
    embedding = await embed(topic)
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT report, created_at FROM (
                SELECT report, created_at, 1 - (embedding <=> $1::vector) AS similarity
                FROM reports ORDER BY embedding <=> $1::vector LIMIT 20
            ) nearest
            WHERE similarity > $2
            ORDER BY created_at DESC LIMIT 2
            """,
            str(embedding), config.ltm_diff_threshold,
        )
    return diff_reports(rows, config.ltm_diff_limit)
