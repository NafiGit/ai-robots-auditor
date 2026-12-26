#!/usr/bin/env python3
"""Audit a robots.txt for AI crawlers: may each bot fetch the path "/"?"""
import argparse
import json
import re
import sys

PATH = "/"
MAY_NOT_APPLY = "robots.txt may not apply"
GENERALLY_IGNORES = "generally ignores robots.txt"

# (token, purpose, caveat). Keep in sync with BOTS in index.html (tested).
BOTS = [
    ("GPTBot", "training", ""),
    ("OAI-SearchBot", "search", ""),
    ("ChatGPT-User", "user fetch", MAY_NOT_APPLY),
    ("ClaudeBot", "training", ""),
    ("Claude-SearchBot", "search", ""),
    ("Claude-User", "user fetch", ""),
    ("PerplexityBot", "search", ""),
    ("Perplexity-User", "user fetch", GENERALLY_IGNORES),
]

BLANKS = " \t\f\v"


def parse(text):
    """Return groups as [{"agents": [...], "rules": [(kind, pattern, line)]}]."""
    groups = []
    group = None
    collecting_agents = False
    for number, raw in enumerate(re.split(r"\r\n|\r|\n", text.lstrip("\ufeff")), 1):
        key, colon, value = raw.split("#", 1)[0].partition(":")
        if not colon:
            continue
        key = key.strip(BLANKS).lower()
        value = value.strip(BLANKS)
        if key == "user-agent":
            if not collecting_agents:
                group = {"agents": [], "rules": []}
                groups.append(group)
                collecting_agents = True
            # "GPTBot/1.0" names the product token "GPTBot".
            group["agents"].append(value.split("/")[0].strip(BLANKS).lower())
        elif key in ("allow", "disallow"):
            # Rules before the first User-agent line belong to no group.
            if group is not None:
                collecting_agents = False
                group["rules"].append((key, value, number))
        # Other records (Sitemap, Crawl-delay, ...) never split a group.
    return groups


def matches(pattern, path):
    """RFC 9309 path match: prefix match with "*" wildcard and "$" end anchor."""
    if not pattern.startswith(("/", "*")):
        return False  # includes the empty "Disallow:", which blocks nothing
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    regex = ".*".join(re.escape(part) for part in re.split(r"\*+", body))
    return re.match(regex + (r"\Z" if anchored else ""), path) is not None


def evaluate(groups, token):
    """Decide whether the bot named `token` may fetch PATH."""
    name = token.lower()
    group_name = token
    selected = [g for g in groups if name in g["agents"]]
    if not selected:
        group_name = "*"
        selected = [g for g in groups if "*" in g["agents"]]
    if not selected:
        group_name = None

    # All groups naming the same agent are merged.
    rules = [rule for g in selected for rule in g["rules"]]
    best = None
    for kind, pattern, line in rules:
        if not matches(pattern, PATH):
            continue
        rank = (len(pattern.encode("utf-8")), kind == "allow")  # tie: Allow wins
        if best is None or rank > best[0]:
            best = (rank, kind, pattern, line)

    return {
        "allowed": best is None or best[1] == "allow",
        "group": group_name,
        "rule": f"{best[1].capitalize()}: {best[2]}" if best else None,
        "line": best[3] if best else None,
        # True when some rule could make another path differ from "/".
        "other_path_rules": any(
            pattern.startswith(("/", "*")) and pattern not in ("/", "/*", "*")
            for _, pattern, _ in rules
        ),
    }


def audit(text):
    groups = parse(text)
    return [
        {"bot": bot, "purpose": purpose, "caveat": caveat, **evaluate(groups, bot)}
        for bot, purpose, caveat in BOTS
    ]


def printable(value):
    """Keep control characters in a hostile file away from the terminal."""
    return "".join(c if c.isprintable() else "?" for c in value)


def format_table(results):
    rows = [("BOT", "PURPOSE", "ROOT /", "GROUP", "DECIDING RULE", "CAVEAT")]
    for r in results:
        rule = f"{r['rule']} (line {r['line']})" if r["rule"] else "none (default allow)"
        rows.append((
            r["bot"],
            r["purpose"],
            "ALLOWED" if r["allowed"] else "BLOCKED",
            r["group"] or "none",
            printable(rule),
            r["caveat"] or "-",
        ))
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip() for row in rows]
    lines.insert(1, "  ".join("-" * w for w in widths))
    partial = [r["bot"] for r in results if r["other_path_rules"]]
    if partial:
        lines.append("")
        lines.append('Note: verdicts cover "/" only. Other paths may differ for: ' + ", ".join(partial))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", default="-", help="robots.txt path, or - for stdin (default)")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = parser.parse_args(argv)

    if args.file == "-" and sys.stdin.isatty():
        parser.error("give a robots.txt path or pipe one on stdin")
    try:
        if args.file == "-":
            data = sys.stdin.buffer.read()
        else:
            with open(args.file, "rb") as handle:
                data = handle.read()
    except OSError as error:
        parser.error(f"cannot read {args.file}: {error.strerror}")

    results = audit(data.decode("utf-8", errors="replace"))
    if args.json:
        print(json.dumps({"path": PATH, "results": results}, indent=2))
    else:
        print(format_table(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
