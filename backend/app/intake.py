"""
Chat intake: turns a conversation into the search inputs, and changes them later.

Providers, in order (NESTIFY_LLM_ORDER, default "claude,groq"):
  - Claude (ANTHROPIC_API_KEY)  - best at following the conversation
  - Groq   (GROQ_API_KEY)       - fast backup
  - Rule-based dialogue manager - always works, no key needed

Whatever a model says, the server only accepts valid values, keeps everything
the visitor already told us, and decides itself when the search can run.
State the browser sends back each turn ("known") carries the values plus a few
private fields: _pending (the question we last asked), _asked (how often we
asked each one) and _suggested_budget (a budget we proposed and they may accept).
"""
import difflib
import json
import logging
import os
import re

import anthropic
import groq
import httpx

log = logging.getLogger("nestify.intake")

# Budget last: by then we know the area and place type, so we can quote real prices.
FIELDS = ["place", "nights", "guests", "room", "budget"]
KEYS = ["place", "lat", "lng", "budget", "guests", "nights", "room", "min_rating", "max_km"]
RATES = {"usd": 42, "eur": 49, "gbp": 56, "pkr": 0.15}

INTAKE_RULES = """You are Nestify's assistant. Nestify finds Airbnb stays in Istanbul close to where a visitor (often an AIESEC intern or exchange student) will work or study every day.

Your job is to learn five things, then the website shows ranked stays:
- place: where they'll be every day (office, campus or area in Istanbul). Also give your best latitude/longitude for it.
- nights: how long they're staying, in nights (1 week = 7, 1 month = 30).
- guests: how many people will stay.
- room: "entire" (a place of their own), "private" (own room in a shared flat) or "any".
- budget: the most they want to pay per night, in Turkish lira. Convert other currencies: 1 USD = 42 TRY, 1 EUR = 49 TRY, 1 GBP = 56 TRY, 1 PKR = 0.15 TRY. A monthly budget divided by 30 is the nightly budget.

How to talk:
- Read the whole conversation and "Known so far". Never ask again for something already known. If they correct something ("actually 3 months"), use the new value.
- Ask for at most two missing things at a time, in one to three short, warm sentences. Vary your wording; never repeat your previous message.
- If they repeat themselves or sound frustrated, briefly acknowledge what you have, then ask only what's still missing, offering simple choices.
- Many visitors don't know what things cost. When budget is missing and the place is known, use the "Price guide" below to tell them the typical range for their area and place type, and propose a specific number. If they agree ("ok", "sounds good", "yes"), use the number you proposed. If they still don't know, use the typical price and tell them they can change it later.
- If they don't mind about guests, use 1. If they don't mind about the place type, use "any". If they say "a month or so", use 30.
- If they ask a quick question about living in Istanbul (neighbourhoods, transport, safety, prices), answer in one or two sentences, then continue.
- If the place is outside Istanbul, say Nestify only covers Istanbul for now.
- Never invent listings, prices or facts beyond the price guide.
- When all five are known, confirm them in one sentence.

Reply with only a JSON object:
{"reply": string, "params": {"place": string|null, "lat": number|null, "lng": number|null, "budget": number|null, "guests": number|null, "nights": number|null, "room": "entire"|"private"|"any"|null, "min_rating": null, "max_km": null}}
Put every known value in params (copy unchanged ones from "Known so far"); null only for what's still unknown."""

REFINE_RULES = """You are Nestify's assistant on the results page. The visitor sees Airbnb stays in Istanbul ranked around their pin and wants to adjust the search.
They can change: place (plus your best latitude/longitude), budget (max TRY per night; 1 USD = 42 TRY, 1 EUR = 49 TRY, 1 GBP = 56 TRY, 1 PKR = 0.15 TRY), guests, nights, room ("entire", "private" or "any"), min_rating (such as 4.7, or null for no limit) and max_km (how far from their place to look, default 8).
Relative requests: "cheaper" lowers budget by about 20%, "more budget" raises it by about 25%, "closer" halves max_km (not below 1), "further" doubles it, "better rated" sets min_rating 4.7.
If they ask what things cost, use the "Price guide". If they ask a quick question about the area or Istanbul, answer briefly. If they want something you can't filter on (a pool, a balcony), say so kindly and suggest checking the listing on Airbnb.
Return all params with changes applied and every other value copied from "Known so far".
reply: one or two short, friendly sentences saying what you changed (or answering them).
Reply with only a JSON object:
{"reply": string, "params": {"place": string|null, "lat": number|null, "lng": number|null, "budget": number|null, "guests": number|null, "nights": number|null, "room": "entire"|"private"|"any"|null, "min_rating": number|null, "max_km": number|null}}"""

SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "params": {
            "type": "object",
            "properties": {
                "place": {"type": ["string", "null"]},
                "lat": {"type": ["number", "null"]},
                "lng": {"type": ["number", "null"]},
                "budget": {"type": ["number", "null"]},
                "guests": {"type": ["integer", "null"]},
                "nights": {"type": ["integer", "null"]},
                "room": {"type": ["string", "null"]},
                "min_rating": {"type": ["number", "null"]},
                "max_km": {"type": ["number", "null"]},
            },
            "required": KEYS,
            "additionalProperties": False,
        },
    },
    "required": ["reply", "params"],
    "additionalProperties": False,
}

# Well-known places, checked before any geocoder. (lat, lng, display name)
PLACES = {
    "levent": (41.0790, 29.0110, "Levent"), "maslak": (41.1086, 29.0200, "Maslak"),
    "taksim": (41.0370, 28.9850, "Taksim"), "kadikoy": (40.9910, 29.0270, "Kadıköy"),
    "besiktas": (41.0430, 29.0050, "Beşiktaş"), "sisli": (41.0600, 28.9870, "Şişli"),
    "mecidiyekoy": (41.0670, 28.9950, "Mecidiyeköy"), "sultanahmet": (41.0055, 28.9768, "Sultanahmet"),
    "karakoy": (41.0225, 28.9770, "Karaköy"), "galata": (41.0256, 28.9742, "Galata"),
    "nisantasi": (41.0510, 28.9930, "Nişantaşı"), "uskudar": (41.0230, 29.0150, "Üsküdar"),
    "atasehir": (40.9920, 29.1240, "Ataşehir"), "bakirkoy": (40.9800, 28.8720, "Bakırköy"),
    "moda": (40.9830, 29.0260, "Moda"), "bebek": (41.0770, 29.0430, "Bebek"),
    "ortakoy": (41.0475, 29.0270, "Ortaköy"), "cihangir": (41.0320, 28.9830, "Cihangir"),
    "fatih": (41.0190, 28.9400, "Fatih"), "kagithane": (41.0800, 28.9730, "Kağıthane"),
    "zincirlikuyu": (41.0680, 29.0100, "Zincirlikuyu"), "etiler": (41.0810, 29.0330, "Etiler"),
    "bostanci": (40.9560, 29.0950, "Bostancı"), "kozyatagi": (40.9750, 29.0950, "Kozyatağı"),
    "beyoglu": (41.0340, 28.9770, "Beyoğlu"), "sariyer": (41.1670, 29.0500, "Sarıyer"),
    "beylikduzu": (40.9820, 28.6400, "Beylikdüzü"), "eminonu": (41.0170, 28.9700, "Eminönü"),
    "kartal": (40.8900, 29.1900, "Kartal"), "bogazici": (41.0840, 29.0510, "Boğaziçi University"),
    "itu": (41.1050, 29.0230, "ITU Ayazağa"), "koc university": (41.2050, 29.0720, "Koç University"),
    "sabanci": (40.8910, 29.3790, "Sabancı University"),
    "istanbul airport": (41.2620, 28.7420, "Istanbul Airport"), "sabiha": (40.8986, 29.3092, "Sabiha Gökçen Airport"),
}


def norm(s: str) -> str:
    s = s.lower()
    for a, b in (("ı", "i"), ("ş", "s"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("ç", "c"), ("i̇", "i"), ("’", "'")):
        s = s.replace(a, b)
    return s


def in_istanbul(lat, lng) -> bool:
    return isinstance(lat, (int, float)) and isinstance(lng, (int, float)) and 40.80 < lat < 41.35 and 28.40 < lng < 29.50


def find_place(text: str):
    t = norm(text)
    hits = [k for k in PLACES if re.search(rf"\b{re.escape(k)}\b", t)]
    if not hits:
        return None
    lat, lng, name = PLACES[max(hits, key=len)]
    return {"lat": lat, "lng": lng, "name": name}


_geo_cache: dict[str, tuple | None] = {}


async def geocode(place: str):
    """Nominatim (OpenStreetMap) lookup limited to Istanbul. Cached per place."""
    key = norm(place).strip()
    if key in _geo_cache:
        return _geo_cache[key]
    result = None
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": place, "format": "json", "limit": 1, "viewbox": "28.40,41.35,29.50,40.80", "bounded": 1},
                headers={"User-Agent": "Nestify/0.1 (student project)"},
            )
            r.raise_for_status()
            hits = r.json()
            if hits:
                lat, lng = float(hits[0]["lat"]), float(hits[0]["lon"])
                if in_istanbul(lat, lng):
                    result = (lat, lng)
    except (httpx.HTTPError, ValueError, KeyError) as e:
        log.warning("geocode failed for %r: %s", place, e)
    _geo_cache[key] = result
    return result


# ---------------- price guide ----------------

def money(v) -> str:
    return f"₺{int(round(v, -1)):,}"


def guide_text(g: dict | None) -> str:
    if not g:
        return "Price guide: not available yet (place unknown)."
    lines = [f"Price guide ({g['where']}, per night, middle half of listings):"]
    for room, label in (("entire", "entire place"), ("private", "private room")):
        s = g.get(room)
        if s:
            lines.append(f"- {label}: {money(s['low'])}–{money(s['high'])}, typical {money(s['mid'])} ({s['n']} listings)")
    return "\n".join(lines)


def suggest_budget(g: dict | None, room: str | None) -> int | None:
    if not g:
        return None
    s = g.get("private" if room == "private" else "entire") or g.get("entire") or g.get("private")
    return int(round(s["mid"] * 1.15 / 50) * 50) if s else None  # a bit above typical, so good places fit


def budget_hint(g: dict | None, room: str | None) -> str:
    if not g:
        return ""
    parts = []
    order = ["private", "entire"] if room == "private" else ["entire", "private"]
    for r in order:
        s = g.get(r)
        if s and (room in (None, "any") or r == room or not parts):
            label = "a place of your own" if r == "entire" else "a private room"
            parts.append(f"{label} usually costs {money(s['low'])}–{money(s['high'])} a night (typical {money(s['mid'])})")
    return f"Near {g['where']}, " + " and ".join(parts) + "." if parts else ""


# ---------------- model providers ----------------

def _conversation(messages, known, guide):
    """The chat so far, with the known values and the price guide added to the latest user turn."""
    turns = [{"role": m["role"], "content": m["content"]} for m in messages if m.get("content")]
    while turns and turns[0]["role"] != "user":
        turns.pop(0)
    if turns and turns[-1]["role"] == "user":
        public = {k: known.get(k) for k in KEYS}
        turns[-1] = {"role": "user", "content": f"Known so far: {json.dumps(public, ensure_ascii=False)}\n{guide_text(guide)}\n\nVisitor: {turns[-1]['content']}"}
    return turns


async def ask_claude(messages, known, guide, rules):
    client = anthropic.AsyncAnthropic()  # reads ANTHROPIC_API_KEY
    resp = await client.beta.messages.create(
        model=os.getenv("CLAUDE_MODEL", "claude-opus-5-5"),
        max_tokens=16000,
        system=rules,
        messages=_conversation(messages, known, guide),
        output_config={"effort": os.getenv("CLAUDE_EFFORT", "low"), "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined the request")
    text = next(b.text for b in resp.content if b.type == "text")
    return json.loads(text)


async def ask_groq(messages, known, guide, rules):
    client = groq.AsyncGroq()  # reads GROQ_API_KEY
    resp = await client.chat.completions.create(
        model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        messages=[{"role": "system", "content": rules}] + _conversation(messages, known, guide),
        response_format={"type": "json_object"},
        temperature=0.3,
        max_completion_tokens=2048,  # gpt-oss thinks before answering; leave room for both
    )
    return json.loads(resp.choices[0].message.content)


PROVIDERS = {
    "claude": (lambda: bool(os.getenv("ANTHROPIC_API_KEY")) and os.getenv("NESTIFY_DISABLE_CLAUDE") != "1", ask_claude,
               (anthropic.APIError, RuntimeError, StopIteration)),
    "groq": (lambda: bool(os.getenv("GROQ_API_KEY")), ask_groq, (groq.APIError,)),
}


async def ask_models(messages, known, guide, rules):
    order = [p.strip() for p in os.getenv("NESTIFY_LLM_ORDER", "claude,groq").split(",") if p.strip() in PROVIDERS]
    for name in order:
        enabled, fn, errors = PROVIDERS[name]
        if not enabled():
            continue
        try:
            out = await fn(messages, known, guide, rules)
            if isinstance(out, dict) and isinstance(out.get("reply"), str) and out["reply"].strip():
                return out, name
        except errors + (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            log.warning("%s failed: %r", name, e)
    return None, "rules"


# ---------------- rule-based dialogue manager ----------------

WORDN = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "couple of": 2, "few": 3}
YES = r"\b(yes|yeah|yep|ok|okay|sure|fine|sounds good|go ahead|that works|perfect|great|do it|alright|deal)\b"
UNSURE = (r"\b(dont know|don't know|do not know|not sure|no idea|idk|unsure|no clue|flexible|you (decide|choose|pick)|"
          r"suggest|recommend|what do you think|how much|typical|average|whatever|depends)\b")
DONT_MIND = r"\b(any|anything|don'?t mind|doesn'?t matter|either|no preference|whatever|not fussy)\b"

ASK = {
    "place": ["Where will you be every day? Name the office, campus or area, like Levent, Maslak or Kadıköy. You can also drop a pin on the map later.",
              "Which part of Istanbul do you need to be close to? Even a neighbourhood or a company name works."],
    "nights": ["How long are you staying? For example 2 weeks, 1 month or 3 months.",
               "Roughly how long is your stay? A guess like “about two months” is fine."],
    "guests": ["Is it just you, or will someone stay with you?",
               "How many people will stay? If it's only you, just say “just me”."],
    "room": ["Would you like a place of your own, or is a private room in a shared flat fine? (Rooms are much cheaper.)",
             "Own apartment, private room, or either is fine?"],
    "budget": ["What's the most you'd like to pay per night? Any currency is fine.",
               "Do you have a nightly budget in mind? If not, say “not sure” and I'll suggest one."],
}
POPULAR = "Popular areas for interns are Levent, Maslak, Şişli, Beşiktaş and Kadıköy."


def parse_rules(text: str) -> dict:
    t = norm(text)
    p = {}
    pl = find_place(text)
    if pl:
        suffix = " office" if re.search(r"office|work|intern|job|company", t) else " campus" if re.search(r"stud|campus|univers|school|exchange", t) else ""
        p.update(place=pl["name"] + suffix, lat=pl["lat"], lng=pl["lng"])

    days = parse_duration(t)
    if days:
        p["nights"] = days

    v = parse_money(t, strict=True)
    if v:
        p["budget"] = v

    g = re.search(r"(\d+|two|three|four|five|six)\s*(people|persons?|ppl|pax|guests?|of us|adults?|friends|persons)\b", t)
    if g:
        p["guests"] = int(g.group(1)) if g.group(1).isdigit() else WORDN[g.group(1)]
    elif re.search(r"\b(alone|just me|only me|solo|myself|by myself|me only|single|just myself)\b", t):
        p["guests"] = 1
    elif re.search(r"\b(with|and) (my|a|her|his) (friend|partner|wife|husband|colleague|sister|brother|girlfriend|boyfriend|gf|bf|roommate|flatmate|mom|mum|dad|cousin)\b|\b(me and|my) (gf|bf|partner|wife|husband)\b|\bcouple\b", t):
        p["guests"] = 2

    if re.search(r"\b(entire|whole|own place|own apartment|own flat|apartment|flat|studio|my own)\b", t):
        p["room"] = "entire"
    elif re.search(r"\b(private room|a room|shared|share|room is fine|room only)\b", t):
        p["room"] = "private"
    return p


UNITS = {"month": 30, "months": 30, "mo": 30, "mos": 30, "mth": 30, "mths": 30, "mnth": 30, "mnths": 30,
         "week": 7, "weeks": 7, "wk": 7, "wks": 7, "night": 1, "nights": 1, "nite": 1, "nites": 1, "day": 1, "days": 1}
SQUASH = lambda w: re.sub(r"(.)\1+", r"\1", w)  # noqa: E731  "weeeks" -> "weks"


def unit_of(word: str) -> int | None:
    """Days per unit for a word, forgiving typos like "weeeks", "mnths", "monts", "wekes"."""
    for k, v in UNITS.items():
        if SQUASH(word) == SQUASH(k):
            return v
    best = difflib.get_close_matches(word, UNITS.keys(), n=1, cutoff=0.72)
    return UNITS[best[0]] if best else None


def parse_duration(t: str) -> int | None:
    for m in re.finditer(r"(\d+(?:\.\d+)?|an?|one|two|three|four|five|six|couple of|few)\s*-?\s*([a-z]{2,9})", t):
        days = unit_of(m.group(2))
        if not days:
            continue
        n = float(m.group(1)) if m.group(1)[0].isdigit() else WORDN.get(m.group(1), 1)
        if 0 < n <= (12 if days == 30 else 52 if days == 7 else 365):
            return int(round(n * days))
    if re.search(r"\b(a|one) month\b|month or so", t):
        return 30
    return None


def parse_money(t: str, strict: bool) -> int | None:
    """A nightly budget in TRY. strict=True needs a currency, 'per night' or the word budget."""
    budget_word = re.search(r"budget|max|under|up to|around|about|spend", t)
    for m in re.finditer(r"(\$|usd|€|eur|£|gbp|₺|tl|try|rs|pkr)?\s*(\d[\d,.]*)\s*(k)?\s*(\$|usd|dollars?|€|eur|euros?|£|gbp|pounds?|₺|tl|try|lira|rs|pkr|rupees?)?\s*(?:a |per |/)?\s*(night|month|week|day)?", t):
        cur, per = m.group(1) or m.group(4) or "", m.group(5)
        if strict and not cur and not budget_word and not per:
            continue
        if not cur and per in ("month", "week") and not budget_word and strict:
            continue
        try:
            v = float(m.group(2).replace(",", "")) * (1000 if m.group(3) else 1)
        except ValueError:
            continue
        rate = (RATES["usd"] if re.search(r"\$|usd|dollar", cur) else RATES["eur"] if re.search(r"€|eur", cur)
                else RATES["gbp"] if re.search(r"£|gbp|pound", cur) else RATES["pkr"] if re.search(r"rs|pkr|rupee", cur) else 1)
        v *= rate
        if per == "month":
            v /= 30
        elif per == "week":
            v /= 7
        if v >= 200:
            return int(round(v / 50) * 50)
    return None


def answer_to_pending(pending: str | None, text: str, known: dict, p: dict):
    """Short answers ("2", "yes", "not sure") make sense only next to the question we asked."""
    t = norm(text).strip()
    bare = re.fullmatch(r"(about |around |maybe |~)?(\d+(?:[.,]\d+)?)\s*(k)?\.?", t)
    if pending == "budget" and "budget" not in p:
        if re.search(YES, t) and known.get("_suggested_budget"):
            p["budget"] = known["_suggested_budget"]
        else:
            v = parse_money(t, strict=False)
            if v:
                p["budget"] = v
    elif pending == "guests" and "guests" not in p:
        if bare and 1 <= float(bare.group(2)) <= 16:
            p["guests"] = int(float(bare.group(2)))
        elif re.search(DONT_MIND, t) or re.search(r"\bme\b", t):
            p["guests"] = 1
    elif pending == "nights" and "nights" not in p and bare:
        n = int(float(bare.group(2)))
        p["nights"] = n * 30 if n <= 12 else n   # "3" after "how long" means months
    elif pending == "room" and "room" not in p and (re.search(DONT_MIND, t) or re.search(UNSURE, t) or re.search(YES, t)):
        p["room"] = "any"


def understood(have: list, p: dict, repeated: bool = False) -> str:
    """Say back exactly what we understood, so the visitor can correct us."""
    if repeated and not have:
        return "Sorry, I have that already. "
    bits = []
    for k in have:
        v = p.get(k)
        if k == "place" and p.get("lat") is not None:
            bits.append(f"near {v}")
        elif k == "nights" and v:
            bits.append(f"{v // 30} month{'s' if v >= 60 else ''}" if v % 30 == 0 else f"{v // 7} week{'s' if v >= 14 else ''}" if v % 7 == 0 else f"{v} nights")
        elif k == "guests" and v:
            bits.append("just you" if v == 1 else f"{v} people")
        elif k == "room" and v:
            bits.append({"any": "any kind of place", "entire": "a place of your own", "private": "a private room"}[v])
        elif k == "budget" and v:
            bits.append(f"up to {money(v)} a night")
    if not bits:
        return ""
    return ("Sorry for asking again. " if repeated else "") + "Got it: " + ", ".join(bits) + ". "


def rules_turn(text: str, known: dict, guide: dict | None, new: dict) -> str:
    """Pick the next thing to say once `new` values are merged. Never repeats the last question word for word."""
    t = norm(text)
    asked = known.get("_asked") or {}
    have = [k for k in FIELDS if new.get(k) is not None and (k != "place" or known.get("lat") is not None)]
    todo = [k for k in FIELDS if known.get(k) is None and k not in have]

    ack = understood(have, known, repeated=bool(known.get("_repeated")))

    # Off-topic or unclear message: say what we need without scolding.
    if not have and not todo:
        return ""
    if not todo:
        return ""
    nxt = todo[0]

    if nxt == "budget":
        hint = budget_hint(guide, new.get("room") or known.get("room"))
        sugg = suggest_budget(guide, new.get("room") or known.get("room"))
        if re.search(UNSURE, t) or asked.get("budget", 0) >= 1:
            if sugg:
                known["_suggested_budget"] = sugg
                return (ack + (hint + " " if hint else "") +
                        f"I'd suggest up to {money(sugg)} a night, which leaves room for good places. Shall I use that? You can change it anytime.")
        q = ASK["budget"][min(asked.get("budget", 0), 1)]
        return ack + (hint + " " if hint else "") + q

    if nxt == "place" and (asked.get("place", 0) >= 1 or re.search(UNSURE, t)):
        return ack + "I need a rough spot in Istanbul to search around. " + POPULAR + " Which is closest to your work or campus?"

    first = ASK[nxt][min(asked.get(nxt, 0), 1)]
    second = ""
    if len(todo) > 1 and todo[1] != "budget" and asked.get(nxt, 0) == 0:
        second = " " + ASK[todo[1]][0]
    return ack + first + second


# ---------------- merging ----------------

async def merge(known: dict, new: dict, refine: bool = False) -> dict:
    out = dict(known)
    place = new.get("place")
    if place and isinstance(place, str) and (place != known.get("place") or known.get("lat") is None):
        hit = find_place(place)
        if hit:
            out.update(place=place, lat=hit["lat"], lng=hit["lng"])
        elif in_istanbul(new.get("lat"), new.get("lng")) and not refine:
            out.update(place=place, lat=float(new["lat"]), lng=float(new["lng"]))
        else:
            geo = await geocode(place)
            if geo:
                out.update(place=place, lat=geo[0], lng=geo[1])
            elif in_istanbul(new.get("lat"), new.get("lng")):
                out.update(place=place, lat=float(new["lat"]), lng=float(new["lng"]))
    for k, lo, hi in (("budget", 200, 500000), ("guests", 1, 16), ("nights", 1, 365)):
        v = new.get(k)
        if isinstance(v, (int, float)) and lo <= v <= hi:
            out[k] = int(round(v))
    if new.get("room") in ("entire", "private", "any"):
        out["room"] = new["room"]
    if refine:
        if "min_rating" in new:
            v = new["min_rating"]
            out["min_rating"] = float(v) if isinstance(v, (int, float)) and 3 <= v <= 5 else None
        if "max_km" in new:
            v = new["max_km"]
            out["max_km"] = float(v) if isinstance(v, (int, float)) and 0.5 <= v <= 25 else (known.get("max_km") or 8)
    return out


def missing(p: dict) -> list:
    return [k for k in FIELDS if p.get(k) is None or (k == "place" and p.get("lat") is None)]


def summary(p: dict) -> str:
    room = {"any": "any kind of place", "entire": "a place of your own", "private": "a private room"}[p["room"]]
    return (f"Perfect: near {p['place']}, {p['nights']} nights, {p['guests']} {'guests' if p['guests'] > 1 else 'guest'}, "
            f"{room}, up to {money(p['budget'])} a night. I've shortlisted your most preferred listings.")


def parse_refine(text: str, known: dict) -> dict:
    t = norm(text)
    p = parse_rules(text)
    if "budget" not in p and known.get("budget"):
        if re.search(r"cheaper|lower (the )?(budget|price)|less expensive|too expensive|save money", t):
            p["budget"] = round(known["budget"] * 0.8 / 50) * 50
        elif re.search(r"more budget|higher (budget|price)|nicer|more expensive|raise (the )?budget|increase (the )?budget", t):
            p["budget"] = round(known["budget"] * 1.25 / 50) * 50
    if re.search(r"closer|nearer|walking distance|walkable", t):
        p["max_km"] = max(1, (known.get("max_km") or 8) / 2)
    elif re.search(r"further|farther|wider|anywhere|more options", t):
        p["max_km"] = min(25, (known.get("max_km") or 8) * 2)
    if re.search(r"better rated|well rated|highly rated|good reviews|top rated|4\.\d", t):
        p["min_rating"] = 4.7
    elif re.search(r"any rating|ignore rating|don'?t care about (the )?rating", t):
        p["min_rating"] = None
    return p


def describe_changes(old: dict, new: dict, guide: dict | None, text: str) -> str:
    bits = []
    if new.get("place") != old.get("place") or new.get("lat") != old.get("lat"):
        bits.append(f"moved your pin to {new['place']}")
    if new.get("budget") != old.get("budget"):
        bits.append(f"set your budget to {money(new['budget'])} a night")
    if new.get("nights") != old.get("nights"):
        bits.append(f"set your stay to {new['nights']} nights")
    if new.get("guests") != old.get("guests"):
        bits.append(f"set guests to {new['guests']}")
    if new.get("room") != old.get("room"):
        bits.append({"any": "included any kind of place", "entire": "kept to places of your own", "private": "switched to private rooms"}[new["room"]])
    if new.get("min_rating") != old.get("min_rating"):
        bits.append(f"kept to places rated {new['min_rating']}+" if new.get("min_rating") else "removed the rating filter")
    if (new.get("max_km") or 8) != (old.get("max_km") or 8):
        bits.append(f"looked within {new['max_km']:g} km of your pin")
    if not bits:
        if re.search(r"price|cost|expensive|how much|budget|typical", norm(text)):
            hint = budget_hint(guide, new.get("room"))
            return (hint + " Tell me a new budget, or say “cheaper”.") if hint else "Tell me a new budget, or say “cheaper”."
        return ("I can change where you'll be, your budget, stay length, guests, place type, "
                "minimum rating or how far to look. For example: “cheaper”, “closer”, “2 of us”.")
    return "Done: I " + (", ".join(bits[:-1]) + " and " if len(bits) > 1 else "") + bits[-1] + "."


# ---------------- main entry ----------------

async def chat(messages: list, known: dict, mode: str = "intake", price_guide=None) -> dict:
    """mode "intake": gather the inputs. mode "refine": change an existing search.
    price_guide(lat, lng) -> dict of typical prices around a point (or None)."""
    state = {k: known.get(k) for k in KEYS}
    state["_asked"] = dict(known.get("_asked") or {})
    state["_pending"] = known.get("_pending")
    state["_suggested_budget"] = known.get("_suggested_budget")
    refine = mode == "refine"
    rules = REFINE_RULES if refine else INTAKE_RULES
    guide = price_guide(state["lat"], state["lng"]) if price_guide else None

    last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    out, provider = await ask_models(messages, state, guide, rules)

    if out is not None:
        reply, new = out["reply"].strip(), out.get("params") or {}
        if not refine:
            new = {k: v for k, v in new.items() if k in KEYS and k not in ("min_rating", "max_km")}
    else:
        reply = None
        if refine:
            new = parse_refine(last_user, state)
        else:
            # Re-read everything the visitor has said (later messages win), so nothing they told us is lost.
            new = {}
            for m in messages:
                if m["role"] == "user":
                    new.update(parse_rules(m["content"]))
            new = {k: v for k, v in new.items() if v is not None and (state.get(k) != v or k in ("lat", "lng"))}
        if not refine:
            answer_to_pending(state["_pending"], last_user, state, new)
        if not new.get("place") and (not refine or re.search(r"\b(move|near|in|at|around)\b", norm(last_user))):
            # "near Bomonti", "office in Esentepe": hand the words after the preposition to the geocoder
            m = re.search(r"\b(?:near|in|at|around|to)\s+([A-Za-zÇĞİÖŞÜçğıöşü0-9.' -]{3,40}?)(?:[,.;!?]|\s+(?:for|from|with|and|about|budget|please)\b|$)", last_user)
            if m and not re.match(r"(?i)(the|a|an|istanbul|turkey|my|me)\s*$", m.group(1).strip()):
                new["place"] = m.group(1).strip()

    params = await merge(state, new, refine)
    if price_guide and params.get("lat") is not None and (guide is None or params.get("lat") != state.get("lat")):
        guide = price_guide(params["lat"], params["lng"])
    if guide and params.get("place"):
        guide = {**guide, "where": params["place"].replace(" office", "").replace(" campus", "")}
    # The visitor told us something we already had: they're repeating themselves.
    params["_repeated"] = (any(new.get(k) is not None and new.get(k) == state.get(k) for k in FIELDS)
                           or bool(re.search(r"already (said|told|gave|answered|mentioned)|i (said|told you)|why (are you )?ask|\bagain\b|repeat", norm(last_user))))
    todo = missing(params)

    # Don't ask the same thing a third time: fill a sensible default and say so.
    assumed = []
    if not refine and reply is None:
        asked0 = state["_asked"]
        for k, default, said in (("nights", 30, "a month"), ("guests", 1, "just you"), ("room", "any", "any kind of place")):
            if k in todo and asked0.get(k, 0) >= 2:
                params[k] = default
                assumed.append(said)
        if assumed:
            todo = missing(params)

    if refine:
        if new.get("place") and params.get("lat") == state.get("lat") and params.get("place") == state.get("place") and new["place"] != state.get("place"):
            reply = f"I couldn't find {new['place']} on the map. Try a nearby area, or drag the pin."
        elif reply is None:
            reply = describe_changes(state, params, guide, last_user)
    elif not todo:
        reply = summary(params)
    elif "place" in todo and new.get("place") and reply is None:
        reply = f"I couldn't find “{new['place']}” on the map. {POPULAR} Which is closest?"
    elif reply is None:
        params["_suggested_budget"] = state.get("_suggested_budget")
        reply = rules_turn(last_user, params, guide, new) or rules_turn("", params, guide, {})
        state["_suggested_budget"] = params.get("_suggested_budget")
    if assumed:
        reply = f"No problem, I'll assume {' and '.join(assumed)} for now (you can change it later). " + (reply or "")

    # Bookkeeping so the next turn understands short answers and doesn't repeat itself.
    pending = todo[0] if todo else None
    asked = state["_asked"]
    if pending:
        asked[pending] = asked.get(pending, 0) + 1
    params.pop("_repeated", None)
    public = {k: params.get(k) for k in KEYS}
    if refine and public.get("max_km") is None:
        public["max_km"] = state.get("max_km") or 8
    private = {"_pending": pending, "_asked": asked, "_suggested_budget": params.get("_suggested_budget") or state.get("_suggested_budget")}
    if not todo:
        private = {"_pending": None, "_asked": {}, "_suggested_budget": None}
    return {"reply": reply, "params": {**public, **private}, "missing": todo, "done": not todo,
            "provider": provider, "mode": mode, "guide": guide}
