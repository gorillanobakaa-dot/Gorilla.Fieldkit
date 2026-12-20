"""Base system measure (G15.11): how far the tool merge waves got, measured, not remembered.

Before (phase 1 audit, PR 1462, 2026-12-14): 628 tool cards, a card list of 20,001 tokens (tiktoken).
Target: 75 workflow commands. This prints the numbers now next to those, so the "after" is a file and a command.
"""

BEFORE_CARDS = 628
BEFORE_TOKENS = 20001
TARGET_CARDS = 75


def card_text(cards):
    """One plain line per card, the way a model reads the list: id and title."""
    return "\n".join(f"{c.get('id', '')} {c.get('title', '')}" for c in cards)


def measure(cards, counter=None):
    """-> dict: cards now, tokens now, against the before numbers and the target."""
    if counter is None:
        from fieldkit.kits import prompt_tokens
        counter = prompt_tokens.count
    tok = counter(card_text(cards))
    n = len(cards)
    left = max(0, n - TARGET_CARDS)
    done = BEFORE_CARDS - n
    planned = BEFORE_CARDS - TARGET_CARDS
    return {
        "cards": n, "before_cards": BEFORE_CARDS, "target_cards": TARGET_CARDS,
        "tokens": tok["tokens"], "token_method": tok["method"],
        "before_tokens": BEFORE_TOKENS,
        "merged_share": round(100.0 * done / planned, 1) if planned else 100.0,
        "cards_left": left, "reached": n <= TARGET_CARDS,
        "next": "fieldkit tools list" if n <= TARGET_CARDS else "fk master (open a wave row for the cards left)",
    }


def human(d):
    lines = [
        f"{'TARGET REACHED' if d['reached'] else 'NOT YET'}: {d['cards']} tool cards now "
        f"(before {d['before_cards']}, target {d['target_cards']}; {d['cards_left']} left to merge)",
        f"merged so far: {d['merged_share']}% of the planned merge",
        f"card list: {d['tokens']} tokens ({d['token_method']}); the before number {d['before_tokens']} "
        "measured the audit's list, so compare the trend, not one run",
    ]
    lines.append(f"NEXT: {d['next']}")
    return "\n".join(lines)

