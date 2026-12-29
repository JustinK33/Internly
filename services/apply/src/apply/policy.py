"""Whether a filled form may be submitted without you. Every reason it may not is listed."""

from apply import sites
from apply.models import FormField, Settings


def blockers(
    settings: Settings,
    site: str,
    fields: list[FormField],
    score: int | None,
    sent_today: int,
    captcha: bool,
) -> list[str]:
    reasons = []
    if settings.mode != "submit":
        reasons.append("Auto fill is set to stop for your review.")
    if settings.paused:
        reasons.append("Auto fill is paused.")
    if site in sites.REVIEW_ONLY:
        reasons.append(
            f"{sites.TITLES.get(site, site.capitalize())} is review only: you press Submit."
        )
    elif site not in settings.unlockedSites:
        reasons.append(f"{site.capitalize()} is still locked until you submit one there yourself.")
    elif site not in settings.submitSites:
        reasons.append(f"Auto submit is off for {site.capitalize()}.")
    if not fields:
        reasons.append("No form fields were found.")
    missing = [f.label for f in fields if f.required and f.state != "filled"]
    if missing:
        reasons.append("Required and not filled: " + "; ".join(missing))
    if captcha:
        reasons.append("A CAPTCHA is waiting for you.")
    if settings.holdGenerated and any(
        f.state == "filled" and (f.source == "salary" or f.free_text) for f in fields
    ):
        reasons.append("A salary or free text answer was used. Check it.")
    if settings.minScore and (score is None or score < settings.minScore):
        shown = "unknown" if score is None else str(score)
        reasons.append(f"The resume score is {shown}, under your {settings.minScore}.")
    if sent_today >= settings.dailyLimit:
        reasons.append("Today's limit for automatic submissions is reached.")
    return reasons
