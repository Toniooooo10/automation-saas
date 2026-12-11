"""A tiny email builder: every email is a list of blocks rendered into one branded layout,
as both HTML and plain text, so all flows look consistent and stay compliant."""

import html
from dataclasses import dataclass, field

from app.core.config import settings

e = html.escape


@dataclass
class RenderedEmail:
    subject: str
    preheader: str
    html: str
    text: str
    cta_url: str | None = None


def money(amount, currency: str = "CAD") -> str:
    try:
        return f"${float(amount):,.2f} {currency}"
    except (TypeError, ValueError):
        return f"{amount} {currency}"


@dataclass
class EmailBuilder:
    subject: str
    preheader: str = ""
    _html: list[str] = field(default_factory=list)
    _text: list[str] = field(default_factory=list)
    cta_label: str | None = None
    cta_url: str | None = None

    def heading(self, text: str) -> "EmailBuilder":
        self._html.append(f"<h1 style='font-size:24px;line-height:1.3;margin:0 0 16px;font-weight:600'>{e(text)}</h1>")
        self._text += [text.upper(), ""]
        return self

    def p(self, text: str) -> "EmailBuilder":
        self._html.append(f"<p style='margin:0 0 16px'>{e(text)}</p>")
        self._text += [text, ""]
        return self

    def bullets(self, items: list[str]) -> "EmailBuilder":
        lis = "".join(f"<li style='margin:0 0 6px'>{e(i)}</li>" for i in items)
        self._html.append(f"<ul style='margin:0 0 16px;padding-left:20px'>{lis}</ul>")
        self._text += [f"  - {i}" for i in items] + [""]
        return self

    def items(self, items: list[dict], currency: str, total=None) -> "EmailBuilder":
        rows = []
        for it in items:
            variant = (
                f"<br><span style='color:#777;font-size:13px'>{e(str(it['variant_title']))}</span>"
                if it.get("variant_title")
                else ""
            )
            rows.append(
                f"<tr><td style='padding:10px 0;border-bottom:1px solid #eee'>{e(str(it['title']))}{variant}</td>"
                f"<td style='padding:10px 0;border-bottom:1px solid #eee;text-align:center;color:#777'>&times;{e(str(it.get('quantity', 1)))}</td>"
                f"<td style='padding:10px 0;border-bottom:1px solid #eee;text-align:right'>{e(money(it.get('price', 0), currency))}</td></tr>"
            )
            self._text.append(f"  - {it['title']} x {it.get('quantity', 1)} ({money(it.get('price', 0), currency)})")
        total_row = ""
        if total is not None:
            total_row = f"<tr><td colspan='3' style='padding:12px 0 0;text-align:right;font-weight:600'>Total: {e(money(total, currency))}</td></tr>"
            self._text.append(f"  Total: {money(total, currency)}")
        self._html.append(
            f"<table width='100%' cellpadding='0' cellspacing='0' style='margin:8px 0 20px;font-size:15px'>{''.join(rows)}{total_row}</table>"
        )
        self._text.append("")
        return self

    def code(self, code: str, label: str) -> "EmailBuilder":
        self._html.append(
            f"<div style='margin:8px 0 20px;padding:16px;border:2px dashed {settings.BRAND_COLOR};border-radius:8px;text-align:center'>"
            f"<div style='font-size:13px;color:#777;margin-bottom:4px'>{e(label)}</div>"
            f"<div style='font-size:22px;font-weight:700;letter-spacing:2px'>{e(code)}</div></div>"
        )
        self._text += [f"{label}: {code}", ""]
        return self

    def button(self, label: str, url: str) -> "EmailBuilder":
        """The email's single call to action. Its link is click-tracked when sent."""
        self.cta_label, self.cta_url = label, url
        self._html.append("{{CTA}}")
        self._text += ["{{CTA}}", ""]
        return self

    def signoff(self) -> "EmailBuilder":
        name = settings.OWNER_NAME
        line = f"{name}, {settings.STORE_NAME}" if name else f"The {settings.STORE_NAME} team"
        self._html.append(f"<p style='margin:24px 0 0'>With love,<br>{e(line)}</p>")
        self._text += ["With love,", line, ""]
        return self

    def render(
        self,
        *,
        tracked_cta_url: str | None,
        unsubscribe_url: str | None,
        open_pixel_url: str | None,
        footer_reason: str | None,
    ) -> RenderedEmail:
        color = settings.BRAND_COLOR
        cta_href = tracked_cta_url or self.cta_url or "#"
        cta_html = (
            f"<p style='text-align:center;margin:28px 0'><a href='{e(cta_href)}' style='background:{color};color:#fff;"
            f"text-decoration:none;padding:14px 32px;border-radius:999px;display:inline-block;font-weight:600'>{e(self.cta_label or '')}</a></p>"
        )
        body = "".join(cta_html if b == "{{CTA}}" else b for b in self._html)
        text_body = "\n".join(f"{self.cta_label}: {cta_href}" if t == "{{CTA}}" else t for t in self._text)

        footer_lines = [settings.STORE_NAME]
        if settings.BUSINESS_ADDRESS:
            footer_lines.append(settings.BUSINESS_ADDRESS)
        if footer_reason:
            footer_lines.append(footer_reason)
        footer_html = "<br>".join(e(x) for x in footer_lines)
        if unsubscribe_url:
            footer_html += f"<br><a href='{e(unsubscribe_url)}' style='color:#999'>Unsubscribe</a>"
        pixel = (
            f"<img src='{e(open_pixel_url)}' width='1' height='1' alt='' style='display:block'>"
            if open_pixel_url
            else ""
        )

        html_doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(self.subject)}</title></head>
<body style="margin:0;background:#f6f3f1;font-family:Georgia,'Times New Roman',serif;color:#2b2523;font-size:16px;line-height:1.6">
<div style="display:none;max-height:0;overflow:hidden">{e(self.preheader)}</div>
<table width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:32px 16px">
<table width="100%" cellpadding="0" cellspacing="0" style="max-width:560px">
<tr><td style="text-align:center;padding:0 0 20px;font-size:20px;letter-spacing:3px;text-transform:uppercase;color:{color}">{e(settings.STORE_NAME)}</td></tr>
<tr><td style="background:#fff;border-radius:12px;padding:36px 32px;font-family:Arial,Helvetica,sans-serif">{body}</td></tr>
<tr><td style="padding:20px 8px;font-size:12px;color:#999;text-align:center;font-family:Arial,Helvetica,sans-serif">{footer_html}</td></tr>
</table>{pixel}
</td></tr></table></body></html>"""

        text_footer = ["--", *footer_lines]
        if unsubscribe_url:
            text_footer.append(f"Unsubscribe: {unsubscribe_url}")
        text = text_body.rstrip() + "\n\n" + "\n".join(text_footer)
        return RenderedEmail(self.subject, self.preheader, html_doc, text, self.cta_url)
