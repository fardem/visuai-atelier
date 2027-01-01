"""The text sent to a model: lead of an extended clip, roles of the references, text before the prompt, prompt, text after it.

web/static/prompt_text.js composes the same text for the page; both run against tests/prompt_text_cases.json.
"""

import re
from collections.abc import Sequence

from .models import MENTION, ROLE_SEPARATOR

MAX_ROLE_CHARS = 300
MAX_TEXT_CHARS = 4000  # text before, text after and snippet, each
BLANK = " \t\r\n"  # Python and JavaScript count different characters as white space; both sides use only these
BLANK_RUN = re.compile(f"[{BLANK}]+")


def clean_role(text: str) -> str:
    """One line: every run of white space becomes a space."""
    return BLANK_RUN.sub(" ", text).strip(" ")


def clean_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip(BLANK)


def mention_name(mention: str, number: int) -> str:
    """The name under which the model knows reference `number`; `mention` as in the model's capabilities."""
    return mention.replace("{n}", str(number))


def compose_prompt(prompt: str, roles: Sequence[str] = (), before: str = "", after: str = "",
                   mention: str = MENTION, separator: str = ROLE_SEPARATOR, lead: str = "") -> str:
    """The parts with a blank line in between, the prompt as typed; an empty role keeps the numbers of the others.

    `lead` is the extend_lead of the model."""
    lines = [mention_name(mention, number) + separator + role
             for number, role in enumerate(map(clean_role, roles), start=1) if role]
    return "\n\n".join(filter(None, (lead, "\n".join(lines), clean_text(before), prompt, clean_text(after))))
