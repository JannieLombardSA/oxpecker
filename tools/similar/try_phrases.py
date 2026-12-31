"""Finds out how often a copied sentence is found in the open databases.

Use: python3 tools/similar/try_phrases.py
Sentences from the main text of open papers are looked up as exact phrases.
The paper itself should be among the answers.
"""

import json
import re
import sys
import time
import urllib.parse
import urllib.request

EUROPE = "https://www.ebi.ac.uk/europepmc/webservices/rest"
ALEX = "https://api.openalex.org/works?per_page=5&select=doi&search="
SCHOLAR = "https://api.semanticscholar.org/graph/v1/snippet/search?limit=5&"
TOPICS = ("dung beetle", "savanna fire", "coral bleaching", "rhinoceros", "phytosociology")
EACH = 6  # sentences of each paper
LONG = 9  # words of a phrase


def get(url):
    """Return the answer of a website as text, or an empty text.

    Arguments:
    url -- the address
    """
    for wait in (2, 6, 15):
        try:
            with urllib.request.urlopen(url, timeout=40) as answer:
                return answer.read().decode("utf-8")
        except OSError as e:
            said = str(e)
            time.sleep(wait)
    print("   no answer:", said, url[:70])
    return ""


def phrases(xml):
    """Return phrases from the main text of a paper.

    Arguments:
    xml -- the full text from Europe PMC
    """
    body = re.search(r"<body.*</body>", xml, re.S)
    out = []
    for part in re.findall(r"<p[ >].*?</p>", body.group(0) if body else "", re.S):
        if "<xref" in part or "<italic" in part:
            continue  # plain sentences only, to test the search itself
        text = re.sub(r"<[^>]+>|&[^;]+;", " ", part)
        for sentence in re.split(r"[.!?]\s", text):
            words = re.findall(r"[A-Za-z'-]+", sentence)
            if len(words) == len(sentence.split()) and len(words) > LONG + 4:
                out.append(" ".join(words[3 : 3 + LONG]))
    step = max(1, len(out) // EACH)
    return out[::step][:EACH]


def main():
    """Look everything up and count what was found."""
    alex = scholar = asked = 0
    for topic in TOPICS:
        query = urllib.parse.quote(f'"{topic}" OPEN_ACCESS:y IN_EPMC:y HAS_FT:y')
        found = json.loads(get(f"{EUROPE}/search?format=json&pageSize=2&query={query}") or "{}")
        for one in found.get("resultList", {}).get("result", []):
            doi = one.get("doi", "").lower()
            xml = get(f"{EUROPE}/{one.get('pmcid')}/fullTextXML")
            print(f"\n{doi} {one.get('title', '')[:80]}")
            for phrase in phrases(xml):
                asked += 1
                quoted = urllib.parse.quote(f'"{phrase}"')
                got = json.loads(get(ALEX + quoted) or "{}").get("results", [])
                a = any(doi in (w["doi"] or "").lower() for w in got)
                hits = json.loads(get(SCHOLAR + urllib.parse.urlencode({"query": phrase})) or "{}").get("data", [])
                bare = " ".join(phrase.lower().split())
                s = any(bare in " ".join(h["snippet"]["text"].lower().split()) for h in hits)
                alex, scholar = alex + a, scholar + s
                print(f"  OpenAlex {'yes' if a else 'no '} ({len(got)})  Semantic Scholar {'yes' if s else 'no '} ({len(hits)})  {phrase}")
                time.sleep(1.2)
    print(f"\n{asked} phrases: OpenAlex {alex}, Semantic Scholar {scholar}")


if __name__ == "__main__":
    sys.exit(main())
