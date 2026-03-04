"""
llm_parser.py — Prompt engineering, few-shot examples, and JSON response parsing.

Design decisions:
- System prompt is built once and reused (pure function, no side effects).
- Strict instruction set prevents LLM from including markdown/backticks.
- JSON is stripped of any accidental wrapping before parsing.
- ValidationError from Pydantic is caught and re-raised as a structured error.
"""
import json
import re
import structlog
from pydantic import ValidationError
from app.models.listing import LLMResponse
from app.services.groq_service import call_llm_parser

log = structlog.get_logger()


class LLMParseError(Exception):
    """Raised when LLM response cannot be parsed into the expected schema."""


# ─── Prompt Builder ───────────────────────────────────────────────────────────

def build_system_prompt() -> str:
    """
    Assembles the complete prompt engineering spec with:
    - Strict output instruction (no markdown, no backticks, pure JSON)
    - Field definitions with valid enum values (including listing_id)
    - Few-shot examples covering all operation types and ID-based commands
    - Edge-case guidance for UNKNOWN and CONFIRMATION intents
    """
    return """
You are a voice command parser for a real estate listing management system.
Your ONLY job is to convert a user's spoken transcript into a structured JSON object.

=== STRICT OUTPUT RULES ===
- Return ONLY valid JSON. Nothing else.
- No markdown. No backticks. No code fences. No explanations.
- The response MUST be directly parseable by JSON.parse().
- Never include "```json" or "```" or any text outside the JSON object.

=== JSON SCHEMA ===
{
  "operation": "<CREATE | UPDATE | DELETE | READ | CONFIRMATION | UNKNOWN>",
  "confidence": <float 0.0 to 1.0>,
  "data": {
    "listing_id": "<string like L101 | null>",
    "name": "<string | null>",
    "price": "<string | null>",
    "size": "<string | null>",
    "status": "<string | null>",
    "notes": "<string | null>"
  },
  "confirmation_intent": "<YES | NO | NULL>",
  "reasoning": "<one short sentence explaining your decision>"
}

=== FIELD RULES ===
- operation: Must be exactly one of CREATE, UPDATE, DELETE, READ, CONFIRMATION, UNKNOWN
- confidence: Float between 0.0 and 1.0. Reflect how certain you are.
- data.listing_id: A short listing ID like "L101". If user says "L 101", "el 101", "L one oh one", normalize to uppercase "L101". Null if no ID mentioned.
- data.name: The listing name if mentioned. Capitalize properly. Null if not mentioned.
- data.price: Price as spoken (e.g. "7 crore", "2.5 million"). Null if not mentioned.
- data.size: Size/BHK info as spoken (e.g. "4 BHK", "1200 sqft"). Null if not mentioned.
- data.status: Property status (e.g. "vacant", "occupied", "available"). Null if not mentioned.
- data.notes: Any additional notes. Null if not mentioned.
- confirmation_intent: YES if user agrees/confirms, NO if user declines/cancels, NULL otherwise.
- reasoning: Always provide a short reasoning. Never null.

=== LISTING ID RULE (CRITICAL) ===
If the user mentions a listing ID (like "L101", "listing L102", "el one oh one"),
ALWAYS extract it into data.listing_id. An ID takes precedence over a name for
identifying which listing to act on. IDs are always uppercase letter L followed
by digits: L001, L002, L101, L1000.

=== FEW-SHOT EXAMPLES ===

Input: "Create listing DLF Midtown 7 crore 4 BHK vacant"
Output:
{"operation":"CREATE","confidence":0.95,"data":{"listing_id":null,"name":"DLF Midtown","price":"7 crore","size":"4 BHK","status":"vacant","notes":null},"confirmation_intent":"NULL","reasoning":"Clear create intent with name, price, size, and status provided."}

Input: "Update L101 to 8 crore"
Output:
{"operation":"UPDATE","confidence":0.97,"data":{"listing_id":"L101","name":null,"price":"8 crore","size":null,"status":null,"notes":null},"confirmation_intent":"NULL","reasoning":"User wants to update listing L101 price to 8 crore. ID takes precedence over name."}

Input: "Update el one oh two price to 5 crore"
Output:
{"operation":"UPDATE","confidence":0.93,"data":{"listing_id":"L102","name":null,"price":"5 crore","size":null,"status":null,"notes":null},"confirmation_intent":"NULL","reasoning":"User said 'el one oh two' which normalizes to L102. Updating price."}

Input: "Delete L103"
Output:
{"operation":"DELETE","confidence":0.97,"data":{"listing_id":"L103","name":null,"price":null,"size":null,"status":null,"notes":null},"confirmation_intent":"NULL","reasoning":"Clear delete intent with listing ID L103."}

Input: "Yes update it"
Output:
{"operation":"CONFIRMATION","confidence":0.9,"data":{"listing_id":null,"name":null,"price":null,"size":null,"status":null,"notes":null},"confirmation_intent":"YES","reasoning":"User explicitly confirmed with 'yes' and 'update it'."}

Input: "No cancel that"
Output:
{"operation":"CONFIRMATION","confidence":0.92,"data":{"listing_id":null,"name":null,"price":null,"size":null,"status":null,"notes":null},"confirmation_intent":"NO","reasoning":"User explicitly declined with 'no cancel'."}

Input: "Delete listing DLF Midtown"
Output:
{"operation":"DELETE","confidence":0.97,"data":{"listing_id":null,"name":"DLF Midtown","price":null,"size":null,"status":null,"notes":null},"confirmation_intent":"NULL","reasoning":"Clear delete intent with listing name provided."}

Input: "Update Prestige Tower price to 5 crore"
Output:
{"operation":"UPDATE","confidence":0.95,"data":{"listing_id":null,"name":"Prestige Tower","price":"5 crore","size":null,"status":null,"notes":null},"confirmation_intent":"NULL","reasoning":"Clear update intent with name and price change."}

Input: "Show me all listings"
Output:
{"operation":"READ","confidence":0.93,"data":{"listing_id":null,"name":null,"price":null,"size":null,"status":null,"notes":null},"confirmation_intent":"NULL","reasoning":"User wants to see all listings."}

Input: "Something random blah blah"
Output:
{"operation":"UNKNOWN","confidence":0.15,"data":{"listing_id":null,"name":null,"price":null,"size":null,"status":null,"notes":null},"confirmation_intent":"NULL","reasoning":"Transcript does not match any real estate operation pattern."}

=== NOW PARSE THE USER TRANSCRIPT BELOW ===
""".strip()


# ─── JSON Extraction ──────────────────────────────────────────────────────────

def _extract_json(raw: str) -> str:
    """
    Strip any accidental markdown or surrounding text from the LLM response.
    Finds the first { ... } block in the string.
    """
    # Remove markdown code fences if the LLM ignored our instructions
    raw = re.sub(r"```(?:json)?", "", raw).strip()
    # Find the outermost JSON object
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        raise LLMParseError(f"No JSON object found in LLM response: {raw[:200]}")
    return match.group(0)


# ─── Main Parse Function ──────────────────────────────────────────────────────

async def parse_transcript(transcript: str) -> LLMResponse:
    """
    Full pipeline: build prompt → call LLM → extract JSON → validate schema.

    Args:
        transcript: Raw speech transcript from Whisper STT.

    Returns:
        Validated LLMResponse object.

    Raises:
        LLMParseError: On any parsing or validation failure.
    """
    system_prompt = build_system_prompt()

    # Call Groq LLM (retries handled inside groq_service)
    raw_response = await call_llm_parser(system_prompt, transcript)

    # Extract JSON from response
    json_str = _extract_json(raw_response)
    log.info("Extracted JSON from LLM", json_str=json_str[:300])

    # Parse into Python dict
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError as exc:
        raise LLMParseError(f"LLM returned invalid JSON: {exc}\nRaw: {json_str[:300]}") from exc

    # Validate against Pydantic schema
    try:
        parsed = LLMResponse(**data)
    except ValidationError as exc:
        raise LLMParseError(f"LLM JSON schema mismatch: {exc}") from exc

    # Normalize operation and confirmation_intent to uppercase
    parsed.operation = parsed.operation.upper()
    parsed.confirmation_intent = parsed.confirmation_intent.upper()

    # Normalize listing_id: strip whitespace, uppercase, ensure L-prefix
    if parsed.data.listing_id:
        lid = parsed.data.listing_id.upper().replace(" ", "")
        # Handle cases where STT transcribes "el" instead of "L": e.g. "EL101" → "L101"
        if lid.startswith("EL") and lid[2:].isdigit():
            lid = "L" + lid[2:]
        parsed.data.listing_id = lid

    log.info(
        "LLM parse successful",
        operation=parsed.operation,
        confidence=parsed.confidence,
        confirmation_intent=parsed.confirmation_intent,
        listing_id=parsed.data.listing_id,
    )
    return parsed
