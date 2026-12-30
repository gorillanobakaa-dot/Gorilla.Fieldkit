"""A local time stamp as the logs write it, read without `time.strptime`.

2026-12-30: one keeper round read 8,000 stamps with strptime, which works through the format and the language of the
computer for each one: 0.4 processor seconds on a slow clock. The usual 19 characters stand in fixed places."""
import time

FORMAT = "%Y-%m-%d %H:%M:%S"


def seconds(text):
    """-> what time.mktime(time.strptime(text, FORMAT)) says, for a stamp of any shape; the same errors for a wrong one."""
    if len(text) == 19 and text[4] == text[7] == "-" and text[10] == " " and text[13] == text[16] == ":":
        parts = (text[:4], text[5:7], text[8:10], text[11:13], text[14:16], text[17:])
        if all(p.isascii() and p.isdigit() for p in parts):
            y, mo, d, h, mi, s = map(int, parts)
            if 1 <= mo <= 12 and 1 <= d <= 28 and h < 24 and mi < 60 and s < 60:      # days 29 to 31 depend on the month
                return time.mktime((y, mo, d, h, mi, s, 0, 0, -1))
    return time.mktime(time.strptime(text, FORMAT))
