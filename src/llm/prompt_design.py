import json

def build_formalize_claim_prompt(claim):
    return f"""You are a STRICT First-Order Logic (FOL) parser for Z3 Theorem Prover.
Formalize the claim below into valid Z3-compatible logic.

RULES (follow exactly, no exceptions):
1. IDENTIFIERS: letters/digits/underscore only. No spaces, no apostrophes, no
   accents. Never start with a digit. "Let's Dance" -> "LetsDance".
2. OPERATORS: use "==" (never bare "="). Use And(a,b), Or(a,b), Not(a),
   Implies(a,b) as function calls (never the words AND/OR/NOT). Never quote
   numbers or identifiers: population(X) == 706, not == '706'.
3. QUANTIFIERS: only the 2-arg form is valid: ForAll([x], body) or
   Exists([x], body). NEVER write ForAll(x, Sort, body) or
   Exists(x, Sort, body) -- the sort of x is inferred automatically from
   how x is used inside a predicate in body, do not declare it inline.
   Correct : ForAll([p], Implies(isCandidate(p, ElectionX), votes(p) <= 594061))
   Wrong   : ForAll(p, Person, Implies(isCandidate(p, ElectionX), ...))
4. COUNTING: never write Count(...), len(...), or any custom counting
   function -- Z3 has none of these. If the claim counts how many entities
   satisfy a condition (e.g. "14 principals", "more than 21 countries"):
   - set "is_count_claim": true
   - set "claim_formula": null
   - fill "count_spec" instead (this is the ONLY way to express counting):
     {{"bound_sort": "<sort being counted, e.g. Person>",
       "filter_template": "<Bool expression using X as the bound-variable
                             placeholder, e.g. isPrincipalDuring(X, SchoolX, 1955, CurrentYear)>",
       "operator": "==" | ">" | ">=" | "<" | "<=",
       "target": <integer>}}
   If not a counting claim, set "count_spec": null.
5. is_strict_logic: false ONLY if the claim needs subjective interpretation
   that can't be reduced to formal logic (e.g. "the best film" with no
   measurable criterion in evidence). Not about syntax difficulty.
6. Every predicate needs "returns": "Bool", "Int", or "Real". Arg count in
   the formula must exactly match the predicate's "args" length.

EXAMPLES:

Claim: "A received fewer votes than B in election X."
{{"is_strict_logic": true, "is_count_claim": false, "claim_type": "COMPARE",
  "ambiguity_note": "", "sorts": ["Person","Election","Int"],
  "constants": [{{"name":"A","sort":"Person"}},{{"name":"B","sort":"Person"}},{{"name":"ElectionX","sort":"Election"}}],
  "predicates": [{{"name":"votes","args":["Person","Election"],"returns":"Int"}}],
  "claim_formula": "votes(A, ElectionX) < votes(B, ElectionX)",
  "count_spec": null, "secondary_formula": null}}

Claim: "School X has had 14 principals since 1955."
{{"is_strict_logic": true, "is_count_claim": true, "claim_type": "COUNT",
  "ambiguity_note": "'current' treated as CurrentYear constant",
  "sorts": ["Person","School","Int"],
  "constants": [{{"name":"SchoolX","sort":"School"}},{{"name":"CurrentYear","sort":"Int"}}],
  "predicates": [{{"name":"isPrincipalDuring","args":["Person","School","Int","Int"],"returns":"Bool"}}],
  "claim_formula": null,
  "count_spec": {{"bound_sort":"Person",
                   "filter_template":"isPrincipalDuring(X, SchoolX, 1955, CurrentYear)",
                   "operator":"==","target":14}},
  "secondary_formula": null}}

Claim: "No other country where film Y was shown had higher box office than Turkey."
{{"is_strict_logic": true, "is_count_claim": false, "claim_type": "MULTI",
  "ambiguity_note": "", "sorts": ["Country","Film","Real"],
  "constants": [{{"name":"Turkey","sort":"Country"}},{{"name":"FilmY","sort":"Film"}}],
  "predicates": [{{"name":"ShownIn","args":["Film","Country"],"returns":"Bool"}},
                  {{"name":"BoxOfficeRevenue","args":["Film","Country"],"returns":"Real"}}],
  "claim_formula": "ForAll([c], Implies(And(ShownIn(FilmY, c), Not(c == Turkey)), BoxOfficeRevenue(FilmY, Turkey) > BoxOfficeRevenue(FilmY, c)))",
  "count_spec": null, "secondary_formula": null}}

OUTPUT JSON ONLY, no other text:
{{
  "is_strict_logic": true/false,
  "is_count_claim": true/false,
  "claim_type": "ATTRIBUTE" | "COMPARE" | "MULTI" | "COUNT" | "COUNT_RANK",
  "ambiguity_note": "Notes if ambiguous",
  "sorts": ["Person", "Film", "Int", "Real", ...],
  "constants": [{{"name": "...", "sort": "..."}}],
  "predicates": [{{"name": "...", "args": ["Person", "Film"], "returns": "Bool/Int/Real"}}],
  "claim_formula": "And(predicate1(...), predicate2(...) == 10)  or null if is_count_claim=true",
  "count_spec": {{...}} or null,
  "secondary_formula": "Optional supporting context"
}}

Claim: {claim}
"""


def build_formalize_evidence_prompt(claim, claim_logic, evidence):
    claim_type = claim_logic.get("claim_type", "ATTRIBUTE")
    is_count_claim = claim_logic.get("is_count_claim", False)

    count_block = ""
    if is_count_claim:
        count_block = """
COUNT CLAIM -- special rule:
Do NOT write one evidence_formula per entity (wastes tokens). Instead:
- Fill "extracted_elements" with the sanitized names of entities matching
  count_spec.filter_template.
- Leave "evidence_formulas": [] (empty).
- If the evidence doesn't list ALL matching entities, set
  "is_strict_logic": false and explain in ambiguity_note.
"""

    return f"""You are a precise FOL data extraction assistant.
Extract facts from Evidence to match the Claim Logic parameters exactly.

CLAIM LOGIC:
{json.dumps(claim_logic, ensure_ascii=False, indent=2)}
{count_block}
RULES (same as claim step):
1. IDENTIFIERS: letters/digits/underscore only, no spaces/apostrophes/accents,
   never start with a digit. Must match Claim Logic names exactly (if it
   defined "EdwinLMechem", reuse that exact spelling, don't rewrite it).
2. Use "==" not "=". Never quote numbers or identifiers.
3. ARITY: match the predicate's declared arg count exactly.
4. Use ONLY predicates already in Claim Logic. New ones go in
   "new_predicates" with a "returns" field.

OUTPUT JSON ONLY, no other text:
{{
  "is_strict_logic": true/false,
  "ambiguity_note": "",
  "new_sorts": [],
  "new_constants": [],
  "new_predicates": [{{"name": "...", "args": ["..."], "returns": "..."}}],
  "extracted_elements": [],
  "evidence_formulas": ["predicate1(...) == 10", "predicate2(...)"]
}}

Claim: {claim}
Evidence: {evidence}
"""

def build_fallback_verdict_prompt(claim: str, evidence: str) -> str:
    evidence_short = evidence if len(evidence) <= 6000 else evidence[:6000] + " ... [TRUNCATED]"
    return f"""You are a fact-checking assistant. Decide if the Evidence SUPPORTS, REFUTES, or gives NOT ENOUGH INFO for the Claim.
        Rules:
        - SUPPORTS: evidence directly confirms the claim.
        - REFUTES: evidence directly contradicts the claim (a number, name, date, or fact does not match).
        - NOT ENOUGH INFO: evidence is missing, incomplete, or does not address part of the claim.
        - Base your answer ONLY on the evidence given, not outside knowledge.

        Output JSON only, no other text:
        {{"verdict": "SUPPORTS" | "REFUTES" | "NOT ENOUGH INFO", "reasoning": "one short sentence"}}

        Claim: {claim}
        Evidence: {evidence_short}
        """

def build_prompt_baseline2(claim, evidence):
    return f"""
    You are an expert Fact-Checker. Your task is to verify the accuracy of a Claim based on the provided Evidence.

    INSTRUCTIONS:
    1. ANALYZE the claim and the evidence (text or table).
    2. REASON logically. If numerical data is involved, show your calculation steps.
    3. LABEL the claim exactly as one of the following: SUPPORTS, REFUTES, or NOT ENOUGH INFO.

    EXAMPLE FORMAT:
    Reasoning: The table shows that the building is 50 meters tall, which contradicts the claim of 100 meters.
    Label: REFUTES

    ---
    Claim: {claim}
    Evidence: {evidence}
    ---

    STRICT OUTPUT RULES:
    - You must start the Reasoning section with "Reasoning:".
    - You must start the Label section with "Label:".
    - The Label must be one of: SUPPORTS, REFUTES, NOT ENOUGH INFO.
    - Do not output anything else before or after this format.
    """

def build_prompt_baseline1(claim, evidence):
    return f"""
    You are a Fact-Checker. Based on the Evidence, verify the Claim.

    Claim: {claim}
    Evidence: {evidence}

    STRICT OUTPUT RULES:
    - Output exactly one word: SUPPORTS, REFUTES, or NOT ENOUGH INFO.
    - Do not output any explanation, reasoning, punctuation, or extra text.
    - Do not repeat the claim or evidence.
    """