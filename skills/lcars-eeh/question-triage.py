"""S457 — one question, one verdict. Per-QUESTION triage of a Validate bundle.

THE FAULT, MEASURED ON THE CAPTAIN'S LIVE RUN (2026-12-23, row 62, F63).
`validate-pause` writes every finding of a Mission into ONE `pending.json`
under ONE `escalationType`, and `work-order.py`'s escalation check refuses the
whole bundle when that type is `scope`. FAM-05 raised 3 questions, FAM-07 raised
7, FAM-08 raised 10, and all seven chunks of the run stopped behind them.

WHAT THIS MODULE IS, AND WHAT IT IS NOT. It is a CLASSIFIER over question TEXT,
plus the composer of the ONE captain-facing message the survivors park as. It
is NOT a second route around the escalation refusal: a question this module
sends to the captain still parks exactly as before, under the same
`escalationType=scope`, refused to every seat by `work-order.py`. Nothing here
widens that guard.

IT NEVER WRITES THE CAPTAIN'S ANSWER LEDGER. The ECH's answers go to
`triage.json`; `answers.json` is HIS, append-only, and this module does not
touch it. See `cmd_validate_pause` for why that distinction is load-bearing.

=============================================================================
SAFETY BEATS COVERAGE — the governing rule of fix round 2
=============================================================================
An OVER-PARK costs the captain one question he did not strictly need to see.
An UNDER-PARK means the factory silently decided something that was his. Those
costs are not symmetric and this module is not tuned to answer as many
questions as possible. Round 1 answered 16 of the real 20 and a fresh tester
defeated the hard guard by four independent routes; the number is now whatever
the safe rules produce, and a smaller number is a BETTER outcome, because the
chunk proceeds either way — which was the entire point.

=============================================================================
THE RULE, STATED PLAINLY
=============================================================================

A question is MECHANICAL — answerable by the ECH itself — only when the repo
settles it COMPLETELY. NECESSARY conditions, all of which must hold:

  RULE 1  It CITES CHECKABLE REPO EVIDENCE — a source path, a commit-ish sha, a
          backticked or quoted identifier, or an enumerated literal list.
          Without one there is nothing in the repo to check.
  RULE 1b (only with a repo root) AT LEAST ONE CITED PATH RESOLVES under that
          root. An ANTI-FABRICATION check, not a completeness one.
  RULE 2  It ASSERTS A CONTRADICTED PREMISE — "the spec says A, but the repo
          holds B". In the structured form `This repo does not:` IS the marker.
  RULE 4  THE CORRECTION IS ITSELF CITED — a rule-1 token after the marker.
  RULE 5  THE REFUTATION IS DECISIVE — it names what the repo DOES hold, not
          only what it lacks, AND carries no GAP MARKER. A refutation that ends
          "The function must be built." has established an absence however many
          positive clauses precede it, so a gap marker OVERRIDES a decisive one.

DISQUALIFYING conditions — ANY of these parks, whatever the evidence:

  RULE 3a DISPOSITION VERB — close, re-target, defer, drop, park, widen,
          abandon, skip, postpone, cancel, re-verify, re-file, re-scope,
          de-scope, shelve, punt, roll out, out of scope. A determined FACT
          plus an undetermined DISPOSITION is still undetermined.
  RULE 3b PREFERENCE / PRIORITY vocabulary.
  RULE 3c A COMMITMENT ACT — spending or paying, making something public or
          reachable without a session, or a permission / credential / access
          grant. Matched as ACTS and CONCEPTS, never as the bare nouns a
          budgeting app is made of (see REFUSED_ACT).
  RULE 6  A PURPOSE OR CAPABILITY CLAUSE — the premise exists to hold up a
          behaviour ("so the client can compare", "to let the client compare",
          "enabling the client to compare", "in order to show"). Refute it and
          the behaviour itself is in question, which is his.
  RULE 7  AN UNANSWERED ASK — a question mark outside a quoted span, or an
          interrogative or an explicit choice between courses of action. THE
          DEEPEST FINDING OF FIX ROUND 2: round 1 looked for no interrogative
          anywhere, so a question ending "Which five of the seven should the
          family nav show?" was recorded BY THE FACTORY AS ITS OWN ANSWER,
          with a reason claiming the repo had settled it. A question that is
          still asking something has not been settled by anything.

ANYTHING THAT DOES NOT AFFIRMATIVELY CLEAR ALL OF THAT PARKS, so ambiguity
parks BY CONSTRUCTION rather than by a judgement call at the margin.

=============================================================================
WHERE THE DISQUALIFIERS RUN, AND WHY IT IS THE WHOLE GUARD
=============================================================================
The twenty real questions are one template, recovered verbatim from the ECH
delegate drive logs:

  DECISION NEEDED — reply (a), (b) or (c), and say what the reachable path
  should do. This design assumes: "<PREMISE>". This repo does not: <EVIDENCE,
  with file:line citations>. (a) BUILD IT ANYWAY ... (b) CUT the parts that
  depend on it. (c) CHANGE THE REPO'S DATA FIRST, then build it as drawn. Your
  answer is recorded ... (ALSO, AND IT IS NOT "you will not see it": ...)

THE BOILERPLATE IS BYTE-IDENTICAL ON ALL TWENTY — verified, one distinct option
block and one distinct postscript across the three bundles. It offers three
courses of action on every finding, the mechanical ones included, and it ENDS
with "say what the reachable path should do", which is itself an explicit ask.
That uniform template is the fault: it made seventeen "the table already
exists" corrections indistinguishable from the genuine product calls.

ROUND 1 GOT THIS DANGEROUSLY WRONG. It extracted the two halves and ran every
rule over the EXTRACT — and because the evidence pattern stopped at the first
`(a)`, every character after the scaffold was DISCARDED BEFORE ANY RULE RAN. A
fresh tester appended, to a real FAM-07 question, each of "Should this Mission
be CLOSED as already fixed, or re-targeted?", a $400/month paid tier plus a
public share link, and an API key and billing credential. ALL THREE SELF-
ANSWERED AS MECHANICAL, while this docstring claimed they never could.

SO THE BOILERPLATE IS NOW STRIPPED **LITERALLY** AND THE REMAINDER IS SCREENED.
`dissect` removes the three exact known literals and keeps everything else as
`screened`; the disqualifiers run over `screened`, which therefore contains the
premise, the evidence, AND anything the template did not account for. The
literals are matched exactly, never with a trailing `.*`, so a reworded or
extended scaffold leaves residue and faces the rules rather than vanishing.
Only the evidence-gathering rules (1, 2, 4, 5, 1b) read the extracted halves.

WHAT IT IS BLIND TO, SAID HERE AND NOT ONLY IN A REPORT.
  · IT DOES NOT RE-DERIVE THE REPO FACT. It checks that a question CITES one
    and that a cited path resolves. A question naming a real file and lying
    about its contents is believed.
  · IT CLASSIFIES TEXT, NOT MEANING. Rules 5, 6 and 7 are surface patterns over
    how a finding is WORDED. A capability restated as a bare repo fact — "the
    client holds the loaded version and the conflict screen shows the opened
    value" — carries no purpose marker and no ask, and this module cannot tell
    it from a schema correction. RULE 7 is the safety net under everything
    rules 5 and 6 cannot catch, and it is a net, not a proof.
  · THE SPLIT IT PRODUCES IS NOT A VERIFIED GROUND TRUTH. Nobody labelled the
    twenty. Two readers of the same bundle disagreed on FAM-07 q3.

Usage:
  question-triage.py classify <questions-file> [--root <repo>]
  question-triage.py triage <questions-file> <record-out> <survivors-out> [--root <repo>]
        Writes the ECH's answers with their reasons to <record-out> — NEVER
        answers.json — and the surviving questions to <survivors-out>.
        Prints "<survivors> <unanchored>". Exit 0 either way.
  question-triage.py message <mission> <stage> <survivors-file>
"""
import json
import re
import sys
from pathlib import Path

# =========================================================================
# THE KNOWN BOILERPLATE, AS EXACT LITERALS
# =========================================================================
# Verified byte-identical across all twenty real questions. Matched literally
# and never with a trailing `.*`, because a greedy tail is how appended text
# disappears — which was DEFECT 1.
BOILERPLATE = (
    ("header",
     "DECISION NEEDED — reply (a), (b) or (c), and say what the reachable "
     "path should do."),
    ("options",
     "(a) BUILD IT ANYWAY — those parts get built, you will not see them here, "
     "and Verify lists them again as unreachable. (b) CUT the parts that "
     "depend on it. (c) CHANGE THE REPO'S DATA FIRST, then build it as drawn. "
     "Your answer is recorded and carried to the later stages as guidance; the "
     "harness does not itself cut anything, change any data, or decide what "
     "gets built."),
    # The per-CHUNK postscript, emitted on the FIRST question of each chunk only
    # (verified: FAM-05 q1, FAM-07 q1, FAM-08 q1 and no others). It says nothing
    # about the question it is attached to, so it must not be read as a
    # per-question flag — and it is stripped as a LITERAL so that anything
    # appended after it stays in `screened`.
    ("postscript",
     'ALSO, AND IT IS NOT "you will not see it": the path this repo CAN reach '
     "was drawn as the minority case, so it is under-specified. Last time the "
     "reachable path shipped with no comparison against the previous period at "
     'all, and a screen reported "N values pulled" for values that can never '
     "be pulled — both reachable, both under-designed."),
)
OPTIONS_LITERAL = BOILERPLATE[1][1]
PREMISE_RE = re.compile(r'This design assumes:\s*"(.*?)"\.\s', re.S)
EVIDENCE_MARKER = "This repo does not:"


def dissect(text):
    """(premise, evidence, screened, form, stripped).

    `screened` is the text MINUS the exact known boilerplate — the premise, the
    evidence and anything the template did not account for. Every disqualifier
    reads it. `premise`/`evidence` are for building the answer and for the
    evidence rules only.
    """
    screened, stripped = text, []
    for name, literal in BOILERPLATE:
        if literal in screened:
            screened = screened.replace(literal, " ")
            stripped.append(name)
    screened = re.sub(r"\s+", " ", screened).strip()

    premise_hit = PREMISE_RE.search(text)
    evidence = None
    if EVIDENCE_MARKER in text:
        tail = text.split(EVIDENCE_MARKER, 1)[1]
        # STOP AT THE SCAFFOLD'S OPTION BLOCK, NOT AT ANY "(a)" — DEFECT 1b.
        # Round 1 stopped at the first `(a)`, which collides with enumerated
        # sub-points inside the evidence: real FAM-08 q4 carries three, so its
        # three counter-examples and its summary line were silently dropped
        # from the answer carried to the later stages.
        cut = tail.find(OPTIONS_LITERAL)
        evidence = (tail[:cut] if cut != -1 else tail).strip().strip(".").strip()
    if premise_hit and evidence:
        return premise_hit.group(1).strip(), evidence, screened, "structured", stripped
    return None, None, screened, "prose", stripped


# =========================================================================
# RULE 1 — checkable repo evidence
# =========================================================================
SOURCE_EXT = ("ts|tsx|js|jsx|mjs|cjs|py|sh|bash|rb|go|rs|java|kt|cs|c|h|cpp|"
              "sql|json|jsonl|md|yml|yaml|html|css|scss|toml|ini|cfg|txt")
EVIDENCE = {
    "path": re.compile(r"\b[\w.@-]+(?:/[\w.@-]+)*\.(?:" + SOURCE_EXT + r")\b"),
    "sha": re.compile(r"\b[0-9a-f]{7,40}\b"),
    "identifier": re.compile(r"`[^`\n]+`|'[A-Za-z_][\w.:/-]*'|\"[A-Za-z_][\w.:/-]*\""),
    "literal-list": re.compile(r"\[\s*['\"][^\]\n]*\]"),
}

# =========================================================================
# RULE 2 — the premise-correction shape (free-prose path only)
# =========================================================================
CONTRADICTION = re.compile(
    r"\b(?:but|however|whereas|actually|already|instead|in fact|"
    r"no longer|does not exist|doesn't exist|do not exist|don't exist|"
    r"cannot be|can not be|can't be|is missing|are missing|was removed|"
    r"has moved|have moved|never existed|not present|only exists)\b",
    re.I)

# =========================================================================
# RULE 3a — disposition verbs
# =========================================================================
DISPOSITION = re.compile(
    r"\b(?:closed?|closing|re-?target(?:ed|ing)?|defer(?:red|ral|ring)?|"
    r"dropp?(?:ed|ing)?|park(?:ed|ing)?|widen(?:ed|ing)?|abandon(?:ed|ing)?|"
    r"skipp?(?:ed|ing)?|postpone[d]?|cancel(?:led|ed|ling)?|"
    r"re-?verif\w*|re-?filed?|re-?scope[d]?|de-?scope[d]?|shelve[d]?|"
    r"punt(?:ed)?|backlog|roll(?:ed)? out|out of scope|in scope|"
    r"scope change)\b",
    re.I)

# =========================================================================
# RULE 3b — preference / priority
# =========================================================================
PREFERENCE = re.compile(
    r"\b(?:do you want|would you prefer|which would you|your call|up to you|"
    r"rather|preference|prioriti[sz]e[d]?|priority|trade-?off|worth it|"
    r"acceptable|nice to have|happy with|if you'd like)\b",
    re.I)

# =========================================================================
# RULE 3c — a COMMITMENT ACT
# =========================================================================
# MEASURED TWICE, CORRECTED TWICE.
#   Round 1 first matched the bare nouns `money`, `cost`, `price`, `budget`,
#   `spending`. On a BUDGETING app that is the product's own vocabulary, and it
#   parked all three canonical mechanical examples on the word "budget". The
#   narrowing to acts was right and is kept.
#   Round 2, DEFECT 3: the verb list was inconsistently inflected —
#   `purchas\w*`/`subscrib\w*` were stems while `spend|pay|buy|bill|charge`
#   were bare, so "we charge £400" hit while "the household is charged £400",
#   "paid £400", "spends £400" and "is billed £400" all MISSED. Every
#   commitment verb is now a stem.
#   Round 2, DEFECT 4: exposure and permission SYNONYMS escaped entirely —
#   "reachable without a session", "opened to unauthenticated readers",
#   "anyone with the link already reads", "write access". Extended by CONCEPT,
#   still not by bare noun.
COMMIT_VERB = (r"spend\w*|pa(?:y|ys|ying|id)|purchas\w*|buy|buys|buying|bought|"
               r"subscrib\w*|upgrad\w*|licen[cs]\w*|bill\w*|charg\w*|approv\w*|"
               r"invoic\w*")
REFUSED_ACT = re.compile(
    # (i) explicit purchase / authority phrases
    r"\b(?:paid (?:tier|plan|account|seat|version)|pay for|paying for|"
    r"subscription fee|licen[cs]e fee|billing account|grant access|"
    r"permission[s]?|credential[s]?|api key|access token|"
    r"write access|read access|admin access|elevated access)\b|"
    # (ii) a currency amount beside a commitment verb, in either order
    r"\b(?:" + COMMIT_VERB + r")\b[^.\n]{0,40}[$£€]\s?\d|"
    r"[$£€]\s?\d[\d,.]*[^.\n]{0,40}\b(?:" + COMMIT_VERB + r")\b|"
    # (iii) making something public or reachable without a session
    r"\b(?:make (?:it |this |them |the \w+ )?public|publicly|go public|"
    r"open[- ]source[d]?|publish(?:ed|ing)?|share link|shareable link|"
    r"without (?:a )?(?:session|sign[- ]in|login|auth\w*)|"
    r"unauthenticated|anonymous(?:ly)? (?:read|access|reach)|"
    r"anyone with the link|exposed? to the internet|exposing it|"
    r"open(?:ed)? to (?:the public|unauthenticated|anyone))\b|"
    # (iv) one role acting on another's data — a permission question in all
    # but name, and the family-roles chunks are full of them
    r"\b(?:\w+ role (?:may|can|already) (?:write|read|edit|delete|see)|"
    r"may already write|already has write)\b|"
    # (v) READS THAT BYPASS AN ACCESS OR SCOPING BOUNDARY. Added in fix round 2
    # after a disagreement worth recording: a fresh tester read real FAM-07 q3
    # — "`access.ts` is still a no-op seam that every read passes through",
    # refuted by "11 files read transactions without it" — as the CAPTAIN'S,
    # while these rules answered it. Its reasoning is sound and this module was
    # wrong: the fact is decisive, but acting on it means choosing between
    # routing eleven files through an access-control boundary and shipping
    # knowing eleven read paths are unprotected. That is an authorization
    # decision, which 3c already refuses in every other form. Concept-level,
    # not a special case for one question, and not a bare noun.
    r"\bbypass\w*|\bunscoped\b|\bnot scoped\b|\baccess[- ]control\b|"
    r"\baccess (?:check|seam|boundary|filter)\b|"
    r"\bread\w*(?:\s+\w+){0,3}\s+without it\b|"
    r"\bwithout (?:the )?(?:access|scoping|authori[sz]ation)\b",
    re.I)

# =========================================================================
# RULE 5 — the refutation must be DECISIVE, and carry no GAP MARKER
# =========================================================================
DECISIVE = re.compile(
    r"ALREADY EXISTS|exists? only as|lives? in|is actually|are actually|"
    r"Stored:|NOT NULL|half (?:is )?true|half holds|"
    r"\bthe only [\w -]{0,40}? (?:is|are)\b|"
    r"\b(?:defines?|declares?|provides?|contains?)\s+[`'\"]?[A-Za-z_]\w*|"
    r"\b(?:has|have|holds?|exposes?|returns?|carries|carry)\s+"
    r"[`'\"]?[A-Za-z_][\w.]*_[\w.]*|"
    r"\bhas [1-9]\d* \w+|\b[1-9]\d* of \d+\b|\b[1-9]\d* (?:values|labels|"
    r"columns|matches|readers|fields|rows|tables|editors)\b|"
    r"=\s*\{|:\s*'[^']+'(?:\s*,\s*'[^']+')+|\[\s*['\"][^\]\n]*\]",
    re.I)

# A-2 / DEFECT: FAM-07 q5 self-answered in round 1 as soon as ONE positive
# clause was added, while the refutation still ended "The function must be
# built." A statement that the drawn thing has to be MADE is an absence
# whatever precedes it, so a gap marker OVERRIDES a decisive match.
GAP_MARKER = re.compile(
    r"\bmust be (?:built|created|added|implemented|written|introduced)\b|"
    r"\bneeds? to be (?:built|created|added|implemented|written)\b|"
    r"\bis (?:a )?placeholder\b|\bplaceholder\(|\bComingLater\b|"
    r"\bis not implemented\b|\bdoes not exist (?:yet|at all)\b|"
    r"\bno (?:server route|route|db function|function|endpoint|table|column)\b|"
    r"\bnothing (?:computes|implements|provides|returns)\b|"
    r"\bnot built\b|\byet to be built\b",
    re.I)

# =========================================================================
# RULE 6 — a PURPOSE or CAPABILITY clause
# =========================================================================
# Round 1 was literally `\bso\b[^.]{0,80}?\bcan\b`, so "so the client can
# compare" parked while "so the client compares", "to let the client compare",
# "enabling the client to compare" and "in order to show" all self-answered —
# trivial paraphrases that do not change the meaning (A-1). Broadened to
# purpose constructions generally. A bare `so` is included: a premise that
# reasons onward from itself at all is doing more than stating a repo fact, and
# over-parking that is the cheap direction.
# A bare `so` was the first round-2 draft and it was TOO BLUNT, measured on the
# real data: it parked FAM-07 q6 — the captain's own canonical mechanical
# example, "the nav labels are these seven" — because its premise ends "so these
# labels are a guess", which is the Validator HEDGING ITS OWN CONFIDENCE, not a
# product capability. So this matches capability and purpose CONSTRUCTIONS: a
# modal ("so X can/may/will/is able to"), an explicit purpose ("in order to",
# "to let", "enabling X to"), or a behaviour verb ("so the screen shows").
# Copulas are deliberately absent — "so X is Y" states a consequence, not a
# capability.
PURPOSE = re.compile(
    r"\bso (?:that )?[^.]{0,60}?\b(?:can|could|may|might|will|would|able to)\b|"
    r"\b(?:in order (?:to|that)|so as to|to let|to allow|to permit|to enable|"
    r"to give|enabl\w+|allow\w+|permitting|which lets|which allows|"
    r"which enables|thereby)\b|"
    r"\bso (?:that )?[^.]{0,60}?\b(?:shows?|displays?|renders?|compares?|"
    r"computes?|surfaces?|presents?|reports?|offers?|lists?|exposes?)\b",
    re.I)

# =========================================================================
# RULE 7 — AN UNANSWERED ASK (new in fix round 2; the deepest finding)
# =========================================================================
BACKTICK_SPAN = re.compile(r"`[^`\n]*`")
# ONLY A SHORT quoted span is code. MEASURED BUG, CAUGHT IN FIX ROUND 2: the
# first version of `mask_quoted` blanked every `"..."` span — and the template
# wraps the WHOLE PREMISE in double quotes (`This design assumes: "<PREMISE>"`),
# so the entire premise was invisible to every disqualifier. FAM-08 q1's "so the
# client can compare field by field" sailed through rule 6 for exactly that
# reason. A quoted code literal is short ('Revoke', 'Home', "USD"); a premise is
# not, so the cap is what separates them.
SHORT_QUOTE_MAX = 40
SHORT_QUOTED = re.compile(r"'[^'\n]{0,%d}'|\"[^\"\n]{0,%d}\""
                          % (SHORT_QUOTE_MAX, SHORT_QUOTE_MAX))
ASK = re.compile(
    r"\?|"
    r"\bshould (?:we|i|it|this|that|these|those|the|they|there|he|his)\b|"
    r"\b(?:what|how|which|who|where|when|why) should\b|"
    r"\bor should\b|\bshould \w+ be\b|"
    r"\bis it better\b|\bwould it be better\b|\bbetter to\b|"
    r"\beither\b[^.]{0,100}\bor\b|\bwe could (?:either|also|instead)\b|"
    r"\b(?:two|three|four|several|both) (?:options|choices|routes|ways)\b|"
    r"\bpick one\b|\bchoose\b|\bchoice between\b|\bwhich of\b|"
    r"\bwhich (?:\w+ ){0,3}of the\b|"
    r"\brecommend\w*\b|\bsuggest\w*\b|"
    r"\bneeds? (?:a|your) (?:decision|ruling|answer|call|steer)\b|"
    r"\bdesign decision\b|\bdirection\b|\byour steer\b|"
    r"\bconfirm whether\b|\blet (?:me|us) know (?:which|whether|if)\b",
    re.I)


def mask_code(text):
    """Blank out backticked spans, SHORT quoted literals, and PATHS.

    A `?` inside code is not an ask: real FAM-08 q2 cites `ctx.member?.` and is
    the ONLY one of the twenty containing a question mark at all. But a premise
    is also quoted by the template, and it must stay visible — see
    SHORT_QUOTED.

    PATHS ARE MASKED BECAUSE A FILENAME IS NOT PROSE. Measured in fix round 2:
    real FAM-07 q3 parked on rule 7 having "matched 'suggestion'" — which was
    the file `internal/apply-suggestion.ts` in a list of eleven read paths.
    `analysis.ts` would likewise read as a preference and `scoped-repository.ts`
    as a scope change. A rule that fires on a filename is not reading the
    question.
    """
    blank = lambda m: " " * len(m.group(0))
    out = BACKTICK_SPAN.sub(blank, text)
    out = EVIDENCE["path"].sub(blank, out)
    return SHORT_QUOTED.sub(blank, out)


def evidence_of(text, limit=None):
    """{kind: [matches]} — every RULE-1 token, UNTRUNCATED by default.

    DEFECT 5: round 1 returned `sorted(set(hits))[:6]` from here, and RULE 1b
    read that same truncated list — so a correction citing seven or more paths
    had only the six alphabetically-first ever checked, and one whose only
    resolving path sorted late was parked as unanchored. The cap is now a
    DISPLAY concern and the callers that check paths get all of them.
    """
    found = {}
    for kind, pattern in EVIDENCE.items():
        hits = pattern.findall(text)
        if hits:
            ordered = sorted(set(hits))
            found[kind] = ordered[:limit] if limit else ordered
    return found


DISQUALIFIERS = (
    ("3c commitment act", REFUSED_ACT,
     "names a commitment act — spending, exposing or granting. Money, "
     "publicity and permission are never the factory's to decide, whatever "
     "evidence they cite."),
    ("3a disposition verb", DISPOSITION,
     "offers a course of action, not just a fact. The repo can settle what IS; "
     "it cannot settle what to DO about it."),
    ("3b preference", PREFERENCE,
     "asks a preference or priority. Nothing in the repo answers what he would "
     "rather have."),
    ("7 unanswered ask", ASK,
     "is still ASKING something — an interrogative or an explicit choice "
     "between courses of action. A question that has not been answered cannot "
     "be its own answer."),
    ("6 purpose or capability clause", PURPOSE,
     "reasons onward from the premise to a purpose or capability, so refuting "
     "it puts that behaviour in question — and what the product should then do "
     "is his, not a fact the repo settles."),
)


def classify(question, root=None):
    """One question -> one verdict, with the reason that produced it."""
    raw = question.strip()
    premise, evidence, screened, form, stripped = dissect(raw)
    out = {"question": raw, "verdict": "captain", "rule": "", "tripped": "",
           "evidence": {}, "answer": "", "reason": "", "form": form,
           "premise": premise or "", "repoSays": evidence or "",
           "boilerplateStripped": stripped}

    # EVERY DISQUALIFIER RUNS OVER `screened` — the premise, the evidence and
    # anything the template did not account for. Running them over the
    # extracted halves is what let four separate attacks through in round 1.
    masked = mask_code(screened)
    for name, pattern, why in DISQUALIFIERS:
        hit = pattern.search(masked)
        if hit:
            out["rule"] = name
            out["tripped"] = hit.group(0).strip()
            out["reason"] = f"parks: {why} (matched {out['tripped']!r})"
            return out

    found = evidence_of(screened, limit=6)
    out["evidence"] = found
    if not found:
        out["rule"] = "1 no checkable evidence"
        out["reason"] = ("parks: cites no path, sha, identifier or literal list, so "
                         "there is nothing in the repo to check it against.")
        return out

    if premise is not None:
        marker, correction = EVIDENCE_MARKER, evidence
    else:
        hit = CONTRADICTION.search(screened)
        if not hit:
            out["rule"] = "2 no contradicted premise"
            out["reason"] = ("parks: asserts no contradicted premise, so it is asking "
                             "for something new rather than correcting a stated fact.")
            return out
        marker, correction = hit.group(0), screened[hit.end():]
        if not evidence_of(correction):
            out["rule"] = "4 correction not cited"
            out["tripped"] = marker
            out["reason"] = (f"parks: contradicts a premise ({marker!r}) but cites "
                             "nothing for the correction, so there is no fact to "
                             "act on.")
            return out

    gap = GAP_MARKER.search(correction)
    if gap:
        out["rule"] = "5 refutation states a gap to be filled"
        out["tripped"] = gap.group(0)
        out["reason"] = (f"parks: the evidence says the drawn thing has to be MADE "
                         f"({gap.group(0)!r}), so whatever positive facts surround "
                         "it, what to build is a decision and not a correction.")
        return out

    decisive = DECISIVE.search(correction)
    if not decisive:
        out["rule"] = "5 refutation is purely negative"
        out["reason"] = ("parks: the evidence says only what the repo LACKS and names "
                         "nothing it holds instead, so there is no corrected fact to "
                         "proceed on — only a decision about what to build.")
        return out

    cited_paths = evidence_of(correction).get("path", [])
    if root is not None and cited_paths:
        if not any((Path(root) / p).exists() for p in cited_paths):
            out["rule"] = "1b no cited path resolves"
            out["tripped"] = cited_paths[0]
            out["unanchored"] = True
            out["reason"] = (f"parks: none of its {len(cited_paths)} cited path(s) "
                             f"exist under the repo root (e.g. {cited_paths[0]!r}), "
                             "so its own premise cannot be anchored to anything.")
            return out

    out["verdict"] = "mechanical"
    out["rule"] = "1+2+4+5 decisive premise correction"
    out["answer"] = correction.strip()
    tokens = ", ".join(f"{k}={v}" for k, v in sorted(
        evidence_of(correction, limit=6).items()))
    out["reason"] = (f"answered by the ECH: the premise is contradicted at {marker!r}, "
                     f"the correction is cited ({tokens}) and it is DECISIVE "
                     f"({decisive.group(0)!r} names what the repo holds, not only what "
                     "it lacks) with no gap left to fill. No disposition, preference, "
                     "commitment act, purpose clause or unanswered ask is in play.")
    return out


def triage(questions, root=None):
    """The whole bundle -> (answered, survivors). Order preserved in both."""
    verdicts = [classify(q, root) for q in questions if q.strip()]
    return ([v for v in verdicts if v["verdict"] == "mechanical"],
            [v for v in verdicts if v["verdict"] == "captain"])


# =========================================================================
# THE ONE CAPTAIN-FACING MESSAGE — composed HERE and only here
# =========================================================================
# DEFECT 6: round 1 had TWO copies of this. `message()`/`recommendation()` here
# were DEAD CODE while the shipping path re-implemented the composition inline
# in `stalled-alarms.py` with its own `gate_recommendation()` — and the suite
# tested the copy nothing called. That is the exact fault S456 fixed one commit
# earlier: three copies of a command line is how the wrong remedy survived in
# three places. `stalled-alarms.py` now calls these two functions.
def message(mission, stage, questions):
    """`questions` is a list of survivor TEXTS, or of classify() dicts.

    The research that set this session's design names the failure of the
    obvious fix: per-item approval produces approval fatigue, "approval rates
    drift towards 100% with seconds spent per item". Twenty gates he
    rubber-stamps is not better than one gate that blocks.
    """
    texts = [q["question"] if isinstance(q, dict) else q for q in questions]
    if not texts:
        return ""
    head = f"Mission {mission} awaiting the captain at {stage}"
    if len(texts) == 1:
        return f"{head}: {texts[0]}"
    body = "; ".join(f"({i}) {t}" for i, t in enumerate(texts, 1))
    return f"{head}: {len(texts)} questions, delivered as one — {body}"


def recommendation(answered, parked):
    """The REC the one message carries. `answered`/`parked` are COUNTS.

    Derived from what the triage actually did, with a reason AND a cost, which
    is the binding rule for a REC next door in `progress-beat.py`.
    """
    if not parked:
        return ""
    if not answered:
        return (f"Answer all {parked} in one pass — they are delivered together "
                "because answering them together is the whole gate; the Mission "
                "advances on the last one, so a partial answer costs another wait."
                if parked > 1 else
                "Answer it and the Mission advances; nothing else is waiting on you.")
    total = answered + parked
    return (f"The ECH already answered {answered} of this gate's {total} findings from "
            f"the repo itself (each with its reason in triage.json); {parked} need you "
            "because they ask what the product should DO, which the repo cannot settle. "
            "Answer them in one pass — the Mission advances on the last one, so a "
            "partial answer costs another wait.")


def _read_questions(path):
    return [line for line in Path(path).read_text().splitlines() if line.strip()]


if __name__ == "__main__":
    argv = sys.argv[1:]
    root = None
    if "--root" in argv:
        i = argv.index("--root")
        root, argv = argv[i + 1], argv[:i] + argv[i + 2:]
    command = argv[0] if argv else ""
    if command == "classify":
        print(json.dumps([classify(q, root) for q in _read_questions(argv[1])],
                         indent=2))
    elif command == "triage":
        answered, survivors = triage(_read_questions(argv[1]), root)
        Path(argv[2]).write_text(json.dumps({
            "_whatThisIs": ("The ECH's OWN answers to mechanical premise-"
                            "corrections. NOT the captain's answers — his live in "
                            "answers.json, which this record never touches."),
            "answeredByEch": answered, "parked": len(survivors),
            "parkedUnanchored": sum(1 for s in survivors if s.get("unanchored")),
            "rule": "skills/lcars-eeh/question-triage.py — see its docstring",
        }, indent=2) + "\n")
        Path(argv[3]).write_text("".join(s["question"] + "\n" for s in survivors))
        print(f"{len(survivors)} {sum(1 for s in survivors if s.get('unanchored'))}")
    elif command == "message":
        print(message(argv[1], argv[2], _read_questions(argv[3])))
    else:
        sys.exit("usage: question-triage.py classify|triage|message ...")
