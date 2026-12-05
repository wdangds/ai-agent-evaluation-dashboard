"""Freeze the one reviewed volatile template metadata field; never edit task text."""

import hashlib
import json
import re
from datetime import date

MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
CLOCK = re.compile(r"""strftime_now\((['"])%d %B %Y\1\)""")


def rendering_template(tokenizer, model):
    original = tokenizer.get_chat_template()
    clock = model.get("render_clock")
    if clock is None:
        if "strftime_now" in original:
            raise ValueError("Volatile template metadata requires an explicit reviewed clock")
        result = original
    else:
        if clock.get("format") != "%d %B %Y" or len(CLOCK.findall(original)) != 1:
            raise ValueError("Unreviewed template clock expression")
        day = date.fromisoformat(clock["date"])
        value = f"{day.day:02d} {MONTHS[day.month - 1]} {day.year:04d}"
        result = CLOCK.sub(lambda _: json.dumps(value), original)
        if "strftime_now" in result:
            raise ValueError("Another volatile clock expression remains")
    expected = model.get("rendering_template_sha256")
    if expected and hashlib.sha256(result.encode()).hexdigest() != expected:
        raise ValueError("Reviewed rendering template changed")
    return result


def render_chat(tokenizer, messages, model):
    return tokenizer.apply_chat_template(
        messages,
        chat_template=rendering_template(tokenizer, model),
        tokenize=False,
        add_generation_prompt=True,
        **model["template_kwargs"],
    )
