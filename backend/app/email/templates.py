"""Reusable, escaped transactional email templates."""

from __future__ import annotations

import html
from dataclasses import dataclass


@dataclass(frozen=True)
class EmailContent:
    subject: str
    text: str
    html: str


def _layout(title: str, body_html: str, footer: str = "") -> str:
    return f"""<!doctype html>
<html><body style="margin:0;padding:0;background:#F8FAFC;font-family:Arial,sans-serif;color:#0F172A;">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#F8FAFC;padding:24px 12px;">
<tr><td align="center">
<table role="presentation" width="100%" style="max-width:560px;background:#FFFFFF;border:1px solid #E2E8F0;border-radius:12px;">
<tr><td style="padding:24px;">
<div style="font-size:13px;font-weight:700;color:#4F46E5;letter-spacing:.04em;">STRESSFREE BD COPILOT</div>
<h1 style="font-size:22px;margin:12px 0 16px;">{html.escape(title)}</h1>
{body_html}
<p style="font-size:11px;color:#64748B;margin-top:24px;">{html.escape(footer)}</p>
</td></tr></table>
</td></tr></table>
</body></html>"""


def _button(url: str, label: str) -> str:
    safe_url = html.escape(url, quote=True)
    return (
        f'<p style="margin:20px 0;"><a href="{safe_url}" '
        'style="display:inline-block;background:#4F46E5;color:#FFFFFF;'
        'padding:11px 18px;border-radius:8px;text-decoration:none;'
        f'font-weight:700;">{html.escape(label)}</a></p>'
    )


def invitation_email(
    *,
    workspace_name: str,
    inviter_name: str | None,
    role: str,
    expires_at: str,
    link: str,
) -> EmailContent:
    workspace = html.escape(workspace_name)
    inviter = html.escape(inviter_name or "A workspace administrator")
    role_safe = html.escape(role)
    expiry = html.escape(expires_at)
    body = (
        f"<p>{inviter} invited you to join <strong>{workspace}</strong> "
        f"as <strong>{role_safe}</strong>.</p>"
        f"{_button(link, 'Accept invitation')}"
        f"<p>This invitation expires on {expiry}. It can be used once. "
        "If you were not expecting it, you can ignore this email.</p>"
    )
    text = (
        f"{inviter_name or 'A workspace administrator'} invited you to join "
        f"{workspace_name} as {role}.\n\n"
        f"Accept the invitation: {link}\n\n"
        f"This invitation expires on {expires_at} and can be used once."
    )
    return EmailContent(
        subject=f"Join {workspace_name} on BD_Copilot",
        text=text,
        html=_layout(
            f"Join {workspace_name}",
            body,
            "BD_Copilot workspace invitation",
        ),
    )


def verification_email(*, email: str, link: str, expires_at: str) -> EmailContent:
    email_safe = html.escape(email)
    body = (
        f"<p>Confirm that <strong>{email_safe}</strong> belongs to you.</p>"
        f"{_button(link, 'Verify email address')}"
        f"<p>This link expires on {html.escape(expires_at)} and can be used once.</p>"
    )
    text = (
        f"Confirm your BD_Copilot email address ({email}).\n\n"
        f"Verify: {link}\n\n"
        f"This link expires on {expires_at} and can be used once."
    )
    return EmailContent(
        subject="Verify your BD_Copilot email address",
        text=text,
        html=_layout("Verify your email", body, "BD_Copilot account security"),
    )


def email_change_email(*, email: str, link: str, expires_at: str) -> EmailContent:
    email_safe = html.escape(email)
    body = (
        f"<p>Confirm the new email address <strong>{email_safe}</strong> for "
        "your BD_Copilot account.</p>"
        f"{_button(link, 'Confirm new email address')}"
        f"<p>This link expires on {html.escape(expires_at)} and can be used once. "
        "Your current email remains active until this confirmation succeeds.</p>"
    )
    text = (
        f"Confirm the new email address {email} for your BD_Copilot account.\n\n"
        f"Confirm: {link}\n\n"
        f"This link expires on {expires_at}. Your current email remains active "
        "until confirmation."
    )
    return EmailContent(
        subject="Confirm your new BD_Copilot email address",
        text=text,
        html=_layout("Confirm your new email", body, "BD_Copilot account security"),
    )


def password_reset_email(*, link: str, expires_at: str) -> EmailContent:
    body = (
        "<p>A password reset was requested for your BD_Copilot account.</p>"
        f"{_button(link, 'Reset password')}"
        f"<p>This link expires on {html.escape(expires_at)} and can be used once. "
        "If you did not request it, no action is required.</p>"
    )
    text = (
        "A password reset was requested for your BD_Copilot account.\n\n"
        f"Reset password: {link}\n\n"
        f"This link expires on {expires_at} and can be used once."
    )
    return EmailContent(
        subject="Reset your BD_Copilot password",
        text=text,
        html=_layout("Reset your password", body, "BD_Copilot account security"),
    )
