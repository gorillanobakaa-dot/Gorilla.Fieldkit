"""
The owner's evasion playbook, made generic public code (plan G9.13): a registry of known stalling and evasion tactics with
keyword patterns, legal implications and counter-moves. No case facts. Used by `fieldkit lex silence`.

Original header:
evasion_playbook.py
----------------------------------------------------------------------------
THE PREDATORY EVASION PLAYBOOK  (Structural Upgrade #3)

A self-contained registry of known administrative stalling and evasion
tactics used by landlords, letting agencies, and institutional actors.

Each tactic entry records:
  * A canonical name and plain-English description
  * Lexical trigger phrases for a fast first-pass keyword sweep
  * The semantic signature used by the LLM for deeper classification
  * The legal implication that should appear in the Silence Report
  * A severity score (1-3) for triage ordering in the final report
----------------------------------------------------------------------------
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


# -- Tactic taxonomy ------------------------------------------------------

class EvasionTactic(str, Enum):
    """
    Canonical identifiers for every classified evasion tactic.
    Using str-Enum so the values serialise cleanly to JSON.
    """
    PROCEDURAL_REROUTING      = "procedural_rerouting"
    AUTHORITY_SHIELDING       = "authority_shielding"
    TOPIC_SUBSTITUTION        = "topic_substitution"
    FALSE_RESOLUTION          = "false_resolution"
    DELAY_INJECTION           = "delay_injection"
    BURDEN_SHIFTING           = "burden_shifting"
    SELECTIVE_ACKNOWLEDGMENT  = "selective_acknowledgment"
    GASLIGHTING               = "gaslighting"
    LEGALESE_OBFUSCATION      = "legalese_obfuscation"
    PURE_SILENCE              = "pure_silence"


# -- Dataclass for a single playbook entry --------------------------------

@dataclass(frozen=True)
class TacticProfile:
    tactic:             EvasionTactic
    name:               str
    description:        str
    semantic_signature: str                  # fed verbatim to the LLM classifier
    keyword_patterns:   tuple[str, ...]      # fast keyword sweep (lower-case)
    legal_implication:  str
    severity:           int                  # 1 = Low, 2 = Medium, 3 = Critical
    counter_moves:      tuple[str, ...]      # recommended tenant responses


# -- The registry ---------------------------------------------------------

PLAYBOOK: dict[EvasionTactic, TacticProfile] = {

    EvasionTactic.PROCEDURAL_REROUTING: TacticProfile(
        tactic      = EvasionTactic.PROCEDURAL_REROUTING,
        name        = "Procedural Re-routing",
        description = (
            "Deflecting a substantive concern to a bureaucratic process in order "
            "to defer obligation and exhaust the complainant."
        ),
        semantic_signature = (
            "The agency avoids the substance of the point by redirecting the tenant "
            "to a formal procedure, a different department, or a form to fill out, "
            "rather than addressing the underlying concern directly."
        ),
        keyword_patterns = (
            "please submit",
            "formal complaint",
            "raise a ticket",
            "contact the relevant department",
            "follow the procedure",
            "through the proper channel",
            "you need to contact",
            "as per our complaints process",
            "raise it with",
            "complaints portal",
            "complaints procedure",
        ),
        legal_implication = (
            "May constitute administrative obstruction where the agency has a statutory "
            "or contractual duty to respond directly (e.g. Landlord & Tenant Act 1985 s.11 "
            "repair obligations, HHSRS). Document every re-routing instruction as evidence "
            "of bad-faith delay."
        ),
        severity     = 2,
        counter_moves = (
            "Acknowledge the process but insist on a substantive answer in the same letter.",
            "State that you are raising the issue in writing to create a legal paper trail.",
            "Note that re-routing does not suspend your statutory rights or the repair obligation timeline.",
        ),
    ),

    EvasionTactic.AUTHORITY_SHIELDING: TacticProfile(
        tactic      = EvasionTactic.AUTHORITY_SHIELDING,
        name        = "Authority Shielding",
        description = (
            "Claiming the issue falls outside the agency's remit or responsibility "
            "in order to avoid engagement - often falsely implying the landlord "
            "alone is liable when the agency is acting as their authorised agent."
        ),
        semantic_signature = (
            "The agency asserts it lacks the authority or responsibility to act on "
            "the tenant's concern, directing the tenant to another party (landlord, "
            "council, head office) without resolving the substantive point."
        ),
        keyword_patterns = (
            "not within our remit",
            "not our responsibility",
            "a matter for the landlord",
            "beyond our control",
            "you would need to speak to",
            "that is a decision for",
            "we are instructed by",
            "we act on behalf of",
            "company policy",
            "our standard template",
            "cannot be changed",
            "cannot be amended",
            "head office",
        ),
        legal_implication = (
            "An agency acting as the landlord's agent is vicariously bound by the "
            "landlord's obligations. Claiming lack of authority may be a false "
            "statement. Record any such claim and seek written confirmation of the "
            "landlord's name and address - a tenant's written request for them is a "
            "right under section 1 of the Landlord and Tenant Act 1985."
        ),
        severity     = 3,
        counter_moves = (
            "Request in writing the full legal name and address of the freeholder/landlord.",
            "Cite agency law: the agent's authority does not extinguish the principal's obligations.",
            "Serve any formal notices simultaneously on both the agency and the landlord.",
        ),
    ),

    EvasionTactic.TOPIC_SUBSTITUTION: TacticProfile(
        tactic      = EvasionTactic.TOPIC_SUBSTITUTION,
        name        = "Topic Substitution",
        description = (
            "Addressing a related but distinct sub-topic to create the false appearance "
            "of engagement while leaving the core concern unanswered."
        ),
        semantic_signature = (
            "The agency's reply discusses a surface-level aspect of the tenant's concern "
            "(e.g. acknowledging a general category) but substitutes a different, less "
            "problematic specific issue for the one the tenant actually raised."
        ),
        keyword_patterns = (),     # detected semantically only - no reliable keywords
        legal_implication = (
            "Creates a misleading paper trail that appears responsive. Courts and "
            "adjudicators treat such selective engagement as evidence of deliberate "
            "avoidance when the real concern is documented in the tenant's letter."
        ),
        severity     = 2,
        counter_moves = (
            "In your follow-up, explicitly note 'Your reply addressed X; my question was about Y.'",
            "Quote your original point verbatim and ask for a direct response to that specific point.",
        ),
    ),

    EvasionTactic.FALSE_RESOLUTION: TacticProfile(
        tactic      = EvasionTactic.FALSE_RESOLUTION,
        name        = "False Resolution",
        description = (
            "Asserting that a concern has been addressed or resolved without "
            "any substantive action having taken place."
        ),
        semantic_signature = (
            "The agency claims that a previous communication, action, or policy already "
            "resolves the tenant's point, even though the tenant's concern remains "
            "substantively unaddressed."
        ),
        keyword_patterns = (
            "as previously stated",
            "we have already addressed",
            "this was resolved",
            "we informed you",
            "as per our earlier",
            "we already explained",
            "refer to our letter of",
            "matter closed",
            "matter is now closed",
            "as previously explained",
        ),
        legal_implication = (
            "Asserting a false resolution in writing may constitute misrepresentation. "
            "A written rebuttal citing why the prior communication did not resolve the "
            "concern is essential - this prevents the agency from relying on the "
            "'already addressed' claim in future proceedings."
        ),
        severity     = 3,
        counter_moves = (
            "State clearly and in writing why the prior communication did not resolve the matter.",
            "Ask for specific evidence of what 'resolution' was carried out (dates, contractors, etc.).",
        ),
    ),

    EvasionTactic.DELAY_INJECTION: TacticProfile(
        tactic      = EvasionTactic.DELAY_INJECTION,
        name        = "Delay Injection",
        description = (
            "Introducing vague, open-ended timelines to defer obligation "
            "without committing to any specific action or date."
        ),
        semantic_signature = (
            "The agency acknowledges a concern but responds only with vague future-tense "
            "commitments that carry no binding timeline, effectively deferring any "
            "obligation indefinitely."
        ),
        keyword_patterns = (
            "in due course",
            "at the earliest opportunity",
            "as soon as possible",
            "we will look into this",
            "under review",
            "being investigated",
            "we will get back to you",
            "we are currently",
            "in the near future",
        ),
        legal_implication = (
            "Under s.11 of the Landlord & Tenant Act 1985 and the HHSRS framework, "
            "repairs must be carried out within a 'reasonable time' of notification. "
            "Each vague delay response restarts a clock of unreasonableness. "
            "Document with dates to build a timeline for a Section 21H or disrepair claim."
        ),
        severity     = 2,
        counter_moves = (
            "Respond demanding a specific committed date by return.",
            "State that if no committed timeline is provided within 14 days you will "
            "seek independent inspection and pursue the cost through appropriate channels.",
        ),
    ),

    EvasionTactic.BURDEN_SHIFTING: TacticProfile(
        tactic      = EvasionTactic.BURDEN_SHIFTING,
        name        = "Burden Shifting",
        description = (
            "Re-attributing obligations that rest with the landlord or agency "
            "onto the tenant, typically by misrepresenting the tenancy agreement "
            "or statutory framework."
        ),
        semantic_signature = (
            "The agency asserts that the tenant is responsible for addressing the "
            "concern - whether through repair, cost, or action - in a manner "
            "inconsistent with the statutory or contractual obligations that "
            "actually rest with the landlord."
        ),
        keyword_patterns = (
            "tenant's responsibility",
            "tenant-caused",
            "as per your tenancy agreement",
            "you should have",
            "you are required to",
            "tenant to arrange",
            "tenant to bear the cost",
            "wear and tear clause",
        ),
        legal_implication = (
            "Clauses in a tenancy agreement that purport to transfer a landlord's "
            "statutory repair obligations (s.11 LTA 1985) to the tenant are void "
            "(s.12 LTA 1985). Any such assertion should be challenged in writing "
            "citing the relevant statute immediately."
        ),
        severity     = 3,
        counter_moves = (
            "Cite s.11 and s.12 of the Landlord & Tenant Act 1985 explicitly.",
            "State that any clause purporting to transfer statutory duties is void as a matter of law.",
            "Request the specific clause number in the tenancy agreement the agency is relying on.",
        ),
    ),

    EvasionTactic.SELECTIVE_ACKNOWLEDGMENT: TacticProfile(
        tactic      = EvasionTactic.SELECTIVE_ACKNOWLEDGMENT,
        name        = "Selective Acknowledgment",
        description = (
            "Responding in detail to minor or uncontested points while systematically "
            "omitting substantive legal concerns - creating the appearance of a full "
            "reply while leaving the critical issues untouched."
        ),
        semantic_signature = (
            "The agency's reply engages with several low-stakes or procedural points "
            "from the tenant's email but conspicuously fails to address the high-priority "
            "legal or factual concerns raised."
        ),
        keyword_patterns = (),     # structural - detected by the DSM, not keywords
        legal_implication = (
            "A pattern of selective acknowledgment is strong evidence of deliberate "
            "evasion and bad faith. It is most powerful when documented across multiple "
            "exchanges. Courts and housing tribunals treat it as indicative of an "
            "intentional strategy rather than an oversight."
        ),
        severity     = 2,
        counter_moves = (
            "In the follow-up, list every unanswered point numerically and request "
            "a numbered response to each.",
            "State that the omissions have been noted and documented.",
        ),
    ),

    EvasionTactic.GASLIGHTING: TacticProfile(
        tactic      = EvasionTactic.GASLIGHTING,
        name        = "Gaslighting",
        description = (
            "Contradicting the tenant's factual account of events, conditions, or "
            "prior communications in order to undermine the tenant's credibility "
            "and destabilise their position."
        ),
        semantic_signature = (
            "The agency disputes or reframes facts that the tenant has clearly "
            "documented, asserts that prior conversations did not occur as described, "
            "or implies the tenant has misunderstood a situation that is plainly evident."
        ),
        keyword_patterns = (
            "you were informed",
            "as we discussed",
            "you agreed to",
            "that is not what was said",
            "there is no record of",
            "we have no record",
            "this was not raised previously",
            "you are mistaken",
            "we accept your withdrawal",
            "your decision to withdraw",
            "as you have decided not to proceed",
            "you no longer wish to proceed",
        ),
        legal_implication = (
            "A written rebuttal citing contemporaneous evidence (inspection reports, "
            "timestamped photos, prior emails) is essential. If the agency has made "
            "a provably false statement in writing, this may constitute misrepresentation "
            "and should be preserved for potential harassment or consumer protection claims."
        ),
        severity     = 3,
        counter_moves = (
            "Respond point-by-point with documentary evidence for each disputed fact.",
            "Explicitly state 'I have documentary evidence to the contrary, which I will "
            "produce if required.'",
        ),
    ),

    EvasionTactic.LEGALESE_OBFUSCATION: TacticProfile(
        tactic      = EvasionTactic.LEGALESE_OBFUSCATION,
        name        = "Legalese Obfuscation",
        description = (
            "Using dense contractual or legal language to confuse the tenant, "
            "obscure obligations, or discourage further challenge."
        ),
        semantic_signature = (
            "The agency's reply contains unusually dense contractual citations, "
            "technical jargon, or lengthy boilerplate that does not directly answer "
            "the tenant's point but creates an impression of legal authority."
        ),
        keyword_patterns = (
            "pursuant to clause",
            "in accordance with the provisions of",
            "without prejudice",
            "notwithstanding the foregoing",
            "save as expressly provided",
            "subject to the terms and conditions",
        ),
        legal_implication = (
            "Dense legalese in a consumer context may be challenged under the Consumer "
            "Rights Act 2015 (fairness of terms) or the Financial Conduct Authority's "
            "clear communications principles. Request plain-English clarification in "
            "writing - refusal is itself noteworthy."
        ),
        severity     = 1,
        counter_moves = (
            "Request a plain-English explanation of what each cited clause means for "
            "your specific situation.",
            "State that you are seeking independent legal advice on the clauses cited.",
        ),
    ),

    EvasionTactic.PURE_SILENCE: TacticProfile(
        tactic      = EvasionTactic.PURE_SILENCE,
        name        = "Pure Silence",
        description = (
            "The agency's reply makes no reference whatsoever to the tenant's point - "
            "the topic is simply absent from the response."
        ),
        semantic_signature = (
            "The tenant raised a specific concern, question, or demand, and the "
            "agency's reply contains no reference, however tangential, to that topic."
        ),
        keyword_patterns = (),     # defined by absence - no keywords possible
        legal_implication = (
            "Silence in response to a direct question or legal demand is admissible "
            "as evidence of tacit acknowledgment or deliberate avoidance. "
            "Ensure the original correspondence is preserved with timestamps. "
            "A follow-up letter noting the specific silence starts the clock "
            "for any subsequent enforcement action."
        ),
        severity     = 2,
        counter_moves = (
            "Send a follow-up within 7 days noting which specific points received no response.",
            "State that silence on a legal point is noted and will be referred to in any "
            "future proceedings.",
        ),
    ),
}


# -- Convenience helpers ---------------------------------------------------

def get_profile(tactic: EvasionTactic) -> Optional[TacticProfile]:
    """Return the TacticProfile for a given tactic, or None."""
    return PLAYBOOK.get(tactic)


def keyword_sweep(text: str) -> list[EvasionTactic]:
    """
    Fast first-pass: scan text for any keyword patterns in the playbook.
    Returns a list of candidate tactics (may include false positives -
    always follow up with semantic classification).
    """
    text_lower = text.lower()
    matches: list[EvasionTactic] = []
    for tactic, profile in PLAYBOOK.items():
        for pattern in profile.keyword_patterns:
            if pattern in text_lower:
                matches.append(tactic)
                break           # one match per tactic is enough for the sweep
    return matches


def tactics_by_severity(severity: int) -> list[TacticProfile]:
    """Return all profiles at or above a given severity threshold."""
    return [p for p in PLAYBOOK.values() if p.severity >= severity]


def llm_classifier_prompt() -> str:
    """
    Build the tactic-classification section of a prompt for the LLM.
    Lists every tactic with its semantic signature so the LLM can
    choose the best fit for an unmatched silence.
    """
    lines = ["Available evasion tactic classifications (choose the single best fit):"]
    for tactic, profile in PLAYBOOK.items():
        lines.append(f"\n  [{tactic.value}]")
        lines.append(f"  Name: {profile.name}")
        lines.append(f"  Semantic signature: {profile.semantic_signature}")
    return "\n".join(lines)
