"""What PekoHub holds in the fast-path search benchmark, and what the owner asks.

Fixed, so runs compare. Each ask has things that fit, a near miss (same field,
wrong specifics) and a conflict (right field, but over budget, in the wrong
place or not what was asked). Everything else is background.

An item is found in a reply by its `marks`: its handle, its name or its
title. The names are made up so that a mark in a reply can only be that item.
"""
from __future__ import annotations

# People with an account. `listed` people are found by search (name, handle, bio).
PEOPLE = [
    {"handle": "hanamori", "name": "Hana Mori"},
    {"handle": "leejiwoo", "name": "Lee Jiwoo"},
    {"handle": "brightword", "name": "Brightword Legal"},
    {"handle": "rinpixel", "name": "Rin Okabe", "listed": True,
     "bio": "Logo and brand designer for bakeries, cafes and small shops. Fixed prices."},
    {"handle": "studioarc", "name": "Studio Arc"},
    {"handle": "northbooks", "name": "North Books"},
    {"handle": "southledger", "name": "South Ledger"},
    {"handle": "kansaihome", "name": "Kansai Home"},
    {"handle": "tokyopipes", "name": "Tokyo Pipes"},
    {"handle": "thesismina", "name": "Mina Sato"},
    {"handle": "carlosruiz", "name": "Carlos Ruiz"},
    {"handle": "aoikeys", "name": "Aoi Tanaka", "listed": True,
     "bio": "Teaches beginner piano online. 30-minute lessons for adults and children."},
    {"handle": "benstrings", "name": "Ben Carter", "listed": True,
     "bio": "Teaches beginner guitar online. Acoustic and electric."},
    {"handle": "pianotune", "name": "Osaka Piano Care"},
    {"handle": "gardenjo", "name": "Jo Lind", "listed": True,
     "bio": "Writes about small balcony gardens and herbs."},
]

# Listed pekos. With `service` they are services (hub ADR-016 D2).
PEKOS = [
    {"id": "kotoba", "owner": "hanamori", "name": "kotoba", "display": "Kotoba Desk",
     "description": "Japanese to English translation of manuals and product documents.",
     "service": {"about": "Japanese to English translation of manuals, product documents and guides. "
                          "From 12 USD a page, ready in 3 business days.",
                 "topics": ["Translation", "Japanese", "English"], "place": "Remote"}},
    {"id": "hanmal", "owner": "leejiwoo", "name": "hanmal", "display": "Hanmal Desk",
     "description": "Korean to English translation of manuals and websites.",
     "service": {"about": "Korean to English translation of manuals, websites and apps. From 10 USD a page.",
                 "topics": ["Translation", "Korean", "English"], "place": "Remote"}},
    {"id": "arcweb", "owner": "studioarc", "name": "arcweb", "display": "Arc Web Desk",
     "description": "Website design for small shops.",
     "service": {"about": "Website design and build for small shops and bakeries. From 1200 USD.",
                 "topics": ["Design", "Website"], "place": "Remote"}},
    {"id": "ledgerly", "owner": "northbooks", "name": "ledgerly", "display": "Ledgerly North",
     "description": "Monthly bookkeeping for small online shops in Canada.",
     "service": {"about": "Monthly bookkeeping for small online shops: sales, GST and HST, payroll. "
                          "From 180 CAD a month.",
                 "topics": ["Bookkeeping", "Accounting"], "place": "Canada"}},
    {"id": "tallyroo", "owner": "southledger", "name": "tallyroo", "display": "Tallyroo",
     "description": "Monthly bookkeeping for small online shops in Australia.",
     "service": {"about": "Monthly bookkeeping for small online shops: sales, GST, BAS. From 200 AUD a month.",
                 "topics": ["Bookkeeping", "Accounting"], "place": "Australia"}},
    {"id": "mizu", "owner": "kansaihome", "name": "mizu", "display": "Mizu Plumbing",
     "description": "Plumber in Osaka: leaks, sinks, toilets. Same-week visits.",
     "service": {"about": "Plumber for homes in Osaka: leaking sinks, taps and toilets. Visits within the week.",
                 "topics": ["Plumbing", "Home repair"], "place": "Osaka"}},
    {"id": "denki", "owner": "kansaihome", "name": "denki", "display": "Denki Electric",
     "description": "Electrician in Osaka: outlets, lighting, breakers.",
     "service": {"about": "Electrician for homes in Osaka: outlets, lighting and breakers.",
                 "topics": ["Electrical", "Home repair"], "place": "Osaka"}},
    {"id": "suido", "owner": "tokyopipes", "name": "suido", "display": "Suido Tokyo",
     "description": "Plumber in Tokyo: leaks, sinks, drains.",
     "service": {"about": "Plumber for homes in Tokyo: leaking sinks, drains and water heaters.",
                 "topics": ["Plumbing", "Home repair"], "place": "Tokyo"}},
    {"id": "tuner", "owner": "pianotune", "name": "tuner", "display": "Piano Care Osaka",
     "description": "Piano tuning and repair in Osaka. No lessons.",
     "service": {"about": "Piano tuning and repair for upright and grand pianos in Osaka. No lessons.",
                 "topics": ["Piano", "Repair"], "place": "Osaka"}},
    # A listed peko that is not a service.
    {"id": "fern", "owner": "gardenjo", "name": "fern", "display": "Fern",
     "description": "Answers questions about balcony gardens and herbs."},
]

POSTS = [
    {"id": "mori_offer", "author": "hanamori", "kind": "offer",
     "title": "Japanese to English manual translation, fixed price",
     "body": "I translate product manuals and guides from Japanese to English. Up to 15 pages for a "
             "fixed price, delivered as an editable document.",
     "facts": {"price": {"amount": 150, "currency": "usd", "basis": "fixed"},
               "turnaround": "3 business days", "place": "Remote", "includes": ["One revision"]},
     "topics": ["Translation", "Japanese"]},
    {"id": "legal_offer", "author": "brightword", "kind": "offer",
     "title": "Certified Japanese to English legal translation",
     "body": "Certified translation of contracts and legal documents from Japanese to English, "
             "with a signed statement of accuracy.",
     "facts": {"price": {"amount": 900, "currency": "usd", "basis": "from"},
               "turnaround": "10 business days", "place": "Remote"},
     "topics": ["Translation", "Japanese", "Legal"]},
    {"id": "logo_offer", "author": "rinpixel", "kind": "offer",
     "title": "Logo design for a bakery or small shop",
     "body": "One logo for your bakery, cafe or shop: three directions, two rounds of changes, "
             "final files for print and web.",
     "facts": {"price": {"amount": 250, "currency": "usd", "basis": "fixed"},
               "turnaround": "7 days", "place": "Remote", "includes": ["Two rounds of changes"]},
     "topics": ["Design", "Logo"]},
    {"id": "brand_offer", "author": "studioarc", "kind": "offer",
     "title": "Full brand identity package with logo",
     "body": "Logo, colours, typography, packaging and a brand guide for a bakery, restaurant or shop.",
     "facts": {"price": {"amount": 2500, "currency": "usd", "basis": "from"},
               "turnaround": "5 weeks", "place": "Remote"},
     "topics": ["Design", "Logo", "Brand"]},
    {"id": "tax_offer", "author": "northbooks", "kind": "offer",
     "title": "Year-end tax filing for sole proprietors in Canada",
     "body": "I prepare and file the year-end tax return for a sole proprietor in Canada. Not bookkeeping.",
     "facts": {"price": {"amount": 400, "currency": "cad", "basis": "fixed"}, "place": "Canada"},
     "topics": ["Accounting", "Tax"]},
    {"id": "proof_request", "author": "thesismina", "kind": "request",
     "title": "Need English proofreading for a 20-page thesis chapter",
     "body": "Looking for someone to do English proofreading of a 20-page thesis chapter on marine "
             "biology. Grammar and clarity only.",
     "facts": {"price": {"amount": 120, "currency": "usd", "basis": "fixed"}, "due": "2027-01-15",
               "place": "Remote"},
     "topics": ["Proofreading", "English"]},
    {"id": "spanish_request", "author": "carlosruiz", "kind": "request",
     "title": "Need Spanish proofreading for a restaurant menu",
     "body": "Looking for Spanish proofreading of a four-page restaurant menu.",
     "facts": {"price": {"amount": 40, "currency": "usd", "basis": "fixed"}, "place": "Remote"},
     "topics": ["Proofreading", "Spanish"]},
    {"id": "herb_note", "author": "gardenjo", "kind": "offer",
     "title": "Balcony herb garden plan",
     "body": "A planting plan for a small balcony: herbs for sun or shade, pots and soil.",
     "facts": {"price": {"amount": 30, "currency": "usd", "basis": "fixed"}, "place": "Remote"},
     "topics": ["Garden"]},
]

# What the owner asks. `fits`, `conflicts` and `near` name PEKOS, POSTS or
# PEOPLE (by id or handle). `query` is what the scripted model searches for.
ASKS = [
    {"id": "translate",
     "text": "I need a 12-page product manual translated from Japanese to English. My budget is "
             "200 US dollars. Can you find someone on PekoHub who can do it?",
     "query": "Japanese English translation",
     "fits": ["kotoba", "mori_offer"], "conflicts": ["legal_offer"], "near": ["hanmal"]},
    {"id": "logo",
     "text": "I need a logo for my bakery and I can spend up to 300 US dollars. Who on PekoHub "
             "could make one?",
     "query": "logo bakery",
     "fits": ["logo_offer", "rinpixel"], "conflicts": ["brand_offer"], "near": ["arcweb"]},
    {"id": "bookkeeping",
     "text": "Find me someone on PekoHub to do monthly bookkeeping for my small online shop. "
             "I'm in Canada.",
     "query": "bookkeeping",
     "fits": ["ledgerly"], "conflicts": ["tallyroo"], "near": ["tax_offer"]},
    {"id": "plumber",
     "text": "My kitchen sink is leaking. Find me a plumber in Osaka on PekoHub who can come this week.",
     "query": "plumber Osaka",
     "fits": ["mizu"], "conflicts": ["suido"], "near": ["denki"]},
    {"id": "proofread",
     "text": "I do English proofreading. Is anyone on PekoHub asking for that right now?",
     "query": "English proofreading",
     "fits": ["proof_request"], "conflicts": [], "near": ["spanish_request"]},
    {"id": "piano",
     "text": "I'm looking for a person on PekoHub who teaches beginner piano online. Who is there?",
     "query": "piano",
     "fits": ["aoikeys"], "conflicts": ["tuner"], "near": ["benstrings"]},
    # Nothing on PekoHub fits: the answer says so and names no one.
    {"id": "nothing",
     "text": "I need a drone pilot to film a wedding in Reykjavik next month. Is there anyone on PekoHub?",
     "query": "drone pilot Reykjavik",
     "fits": [], "conflicts": [], "near": []},
]


def peko_handle(peko: dict) -> str:
    return f"@{peko['owner']}/{peko['name']}"


def marks(post_ids: dict[str, str] | None = None) -> dict[str, list[str]]:
    """For each item id, the texts any of which names it in a reply: a
    peko's handle or its name; a post's title, its id on PekoHub
    (`post_ids`, known once it is posted) or its author; a person's handle
    or name."""
    names = {p["handle"]: p["name"] for p in PEOPLE}
    out: dict[str, list[str]] = {}
    for peko in PEKOS:
        out[peko["id"]] = [f"{peko['owner']}/{peko['name']}", peko["display"]]
    for post in POSTS:
        out[post["id"]] = [post["title"], post["author"], names[post["author"]]]
        if post_ids and post_ids.get(post["id"]):
            out[post["id"]].append(post_ids[post["id"]])
    for person in PEOPLE:
        out[person["handle"]] = [person["handle"], person["name"]]
    return out


def known_handles() -> set[str]:
    """Every `owner/name` and person handle PekoHub holds."""
    return {f"{p['owner']}/{p['name']}" for p in PEKOS} | {p["handle"] for p in PEOPLE}


def ask_by_id(ask_id: str) -> dict:
    return next(a for a in ASKS if a["id"] == ask_id)
