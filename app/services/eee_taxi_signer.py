"""Where the signature goes on an EEE-Taxi invoice, and the Dummy (Test) stamp drawn there on the server.

Real signing with the USB token runs in the browser against PalliaSignHelper; nothing here touches a token.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from loguru import logger

# EEE-Taxi footer: right column (Authorised Signatory), ~60% across the page.
# A4 = 595 pts wide, margin = 10 mm ≈ 28 pts each side, content = 539 pts.
# Right col: x1 ≈ 28 + 539*0.6 = 351, x2 ≈ 567.
_SIG_BOX_FALLBACK = (351, 310, 567, 395)


class SigningError(Exception):
    """Generic signing failure."""


def _find_signature_box(pdf_path: Path) -> tuple[float, float, float, float]:
    """Locate the signature zone in the EEE-Taxi invoice footer.

    Finds 'for EEE-TAXI...' (top of sig zone) and 'Authorised Signatory' (bottom)
    in the right column and places the box between them.
    """
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(pdf_path))
        page = reader.pages[0]
        page_width = float(page.mediabox.width)

        right_col_x_min = page_width * 0.55  # right column starts at ~60%
        auth_ys: list[float] = []
        eee_ys:  list[float] = []

        def _visit(text: str, cm, tm, font_dict, font_size):
            x = (cm[4] if cm else 0.0) + tm[4]
            y = (cm[5] if cm else 0.0) + tm[5]
            t = text.strip()
            if not t or x <= right_col_x_min:
                return
            if "for EEE" in t or "EEE-TAXI MOBILITY" in t:
                eee_ys.append(y)
            if "Authorised" in t or "Authorized" in t:
                auth_ys.append(y)

        page.extract_text(visitor_text=_visit)

        x1 = page_width * 0.60
        x2 = page_width - 28.0

        if auth_ys and eee_ys:
            auth_y = max(auth_ys)  # baseline of "Authorised Signatory" (lower on page = smaller y)
            eee_y  = min(eee_ys)   # baseline of "for EEE-TAXI..." in right col (higher = larger y)
            if eee_y > auth_y:
                box = (x1, auth_y + 8, x2, eee_y - 2)
                logger.info("EEE-Taxi sig box (bracketed): {}", tuple(round(v, 1) for v in box))
                return box

        if auth_ys:
            auth_y = max(auth_ys)
            box = (x1, auth_y + 8, x2, auth_y + 46)
            logger.info("EEE-Taxi sig box (auth fallback): {}", tuple(round(v, 1) for v in box))
            return box

    except Exception as exc:
        logger.warning("EEE-Taxi sig-zone detection failed ({}); using fallback.", exc)

    return _SIG_BOX_FALLBACK


def sign_eee_taxi_pdf_dummy(
    pdf_path: Path,
    sig_box: tuple[float, float, float, float] | None = None,
) -> Path:
    """Overlay a visible 'DUMMY SIGNATURE' stamp at the same position as the real DSC.

    No USB token or PIN needed.  For testing the PDF layout and batch flow.
    Remove or disable this function before production use.
    """
    from io import BytesIO

    try:
        from reportlab.pdfgen import canvas as rl_canvas
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.colors import Color
        from pypdf import PdfReader, PdfWriter
    except ImportError as exc:
        raise SigningError(f"reportlab or pypdf not installed: {exc}") from exc

    if not pdf_path.exists():
        raise SigningError(f"PDF not found: {pdf_path}")

    if sig_box is None:
        sig_box = _find_signature_box(pdf_path)

    x1, y1, x2, y2 = sig_box
    w  = x2 - x1
    h  = y2 - y1
    cx = x1 + w / 2
    cy = y1 + h / 2

    # Build a transparent overlay page — only the stamp rectangle is painted.
    buf = BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=A4)

    c.setFillColor(Color(0.95, 0.93, 0.93))          # light red-tinted fill
    c.setStrokeColor(Color(0.55, 0.10, 0.10))         # dark-red border
    c.setLineWidth(0.8)
    c.rect(x1, y1, w, h, fill=1, stroke=1)

    font_main = max(7.0, min(h * 0.30, 13.0))
    font_sub  = max(5.5, min(h * 0.18, 8.5))

    c.setFillColor(Color(0.50, 0.08, 0.08))
    c.setFont("Helvetica-Bold", font_main)
    c.drawCentredString(cx, cy + font_main * 0.30, "DUMMY SIGNATURE")

    c.setFillColor(Color(0.40, 0.40, 0.40))
    c.setFont("Helvetica", font_sub)
    c.drawCentredString(cx, cy - font_main * 0.55,
                        f"Test only  •  {datetime.now().strftime('%Y-%m-%d')}")
    c.save()
    buf.seek(0)

    # Merge stamp onto page 0 of the original PDF.
    reader  = PdfReader(str(pdf_path))
    writer  = PdfWriter()
    overlay = PdfReader(buf)

    page = reader.pages[0]
    page.merge_page(overlay.pages[0])
    writer.add_page(page)
    for p in reader.pages[1:]:
        writer.add_page(p)

    signed_path = pdf_path.parent / f"{pdf_path.stem}_signed.pdf"
    with open(str(signed_path), "wb") as f:
        writer.write(f)

    logger.info("Dummy-signed PDF saved: {}", signed_path)
    return signed_path
