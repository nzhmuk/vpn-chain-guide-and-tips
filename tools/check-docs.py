#!/usr/bin/env python3
"""Checks the documentation: links, anchors and English/Russian pairs.

Run from anywhere:  python3 tools/check-docs.py
Exit code 0 = everything is fine, 1 = problems found (they are printed).

Checks:
  - every relative link points to an existing file;
  - every #anchor exists on the target page (GitHub's heading-to-anchor rules);
  - every English page X.md has a Russian pair X.ru.md and the other way round;
  - each pair has the same number of headings, code blocks and table rows;
  - each page starts with the language switcher pointing to its pair.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

CODE = re.compile(r"```.*?```", re.S)


def pages():
    out = [f for f in ("README.md", "README.ru.md") if os.path.exists(f)]
    if os.path.isdir("docs"):
        out += sorted(os.path.join("docs", f) for f in os.listdir("docs") if f.endswith(".md"))
    if os.path.isdir("plan-b"):
        out += sorted(os.path.join("plan-b", f) for f in os.listdir("plan-b") if f.endswith(".md"))
    return out


def slug(heading):
    h = re.sub(r"`|\*\*", "", heading).strip().lower()
    h = re.sub(r"[^\w\- ]", "", h)
    return h.replace(" ", "-")


def pair_of(path):
    return path[:-6] + ".md" if path.endswith(".ru.md") else path[:-3] + ".ru.md"


def stats(text):
    no_code = CODE.sub("", text)
    return {
        "headings": len(re.findall(r"^#{1,6} ", no_code, re.M)),
        "code blocks": len(CODE.findall(text)),
        "table rows": len(re.findall(r"^\|", no_code, re.M)),
    }


def main():
    files = pages()
    texts = {f: open(f, encoding="utf-8").read() for f in files}
    anchors = {f: {slug(h) for h in re.findall(r"^#{1,6} (.+)$", CODE.sub("", t), re.M)} for f, t in texts.items()}
    problems = []
    links = 0

    for f, text in texts.items():
        for link in re.findall(r"\]\(([^)\s]+)\)", CODE.sub("", text)):
            if re.match(r"[a-z]+:", link):
                continue
            links += 1
            path, _, frag = link.partition("#")
            target = os.path.normpath(os.path.join(os.path.dirname(f), path)) if path else f
            if not os.path.exists(target):
                problems.append(f"{f}: link to a missing file: {link}")
            elif frag and target in anchors and frag not in anchors[target]:
                problems.append(f"{f}: link to a missing section: {link}")

        pair = pair_of(f)
        if pair not in texts:
            problems.append(f"{f}: no translation pair {pair}")
            continue
        switcher = os.path.basename(pair)
        if f"]({switcher})" not in "\n".join(text.splitlines()[:4]):
            problems.append(f"{f}: language switcher to {switcher} missing near the top")
        if not f.endswith(".ru.md"):
            a, b = stats(text), stats(texts[pair])
            for k in a:
                if a[k] != b[k]:
                    problems.append(f"{f} vs {pair}: different number of {k} ({a[k]} vs {b[k]}) - translation out of sync?")

    for p in problems:
        print("PROBLEM:", p)
    print(f"Checked {len(files)} pages, {links} links: {len(problems)} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
