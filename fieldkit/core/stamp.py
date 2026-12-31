"""A local time stamp as the logs write it, read without `time.strptime`.

2026-12-30: one keeper round read 8,000 stamps with strptime, which works through the format and the language of the
computer for each one: 0.4 processor seconds on a slow clock. The usual 19 characters stand in fixed places."""
import re
import time

FORMAT = "%Y-%m-%d %H:%M:%S"
# days 29 to 31 depend on the month: those go to strptime
USUAL = re.compile(r"(\d{4})-(0[1-9]|1[0-2])-(0[1-9]|1\d|2[0-8]) ([01]\d|2[0-3]):([0-5]\d):([0-5]\d)", re.ASCII)


def seconds(text):
    """-> what time.mktime(time.strptime(text, FORMAT)) says, for a stamp of any shape; the same errors for a wrong one."""
    usual = USUAL.fullmatch(text)
    if usual:
        return time.mktime((*map(int, usual.groups()), 0, 0, -1))
    return time.mktime(time.strptime(text, FORMAT))
