# ai-robots-auditor

![Blanket block audit showing all eight AI bots blocked](docs/blanket-block.png)

![Allow search, block training audit showing only training bots blocked](docs/allow-search-block-training.png)

AI companies run several crawlers with different jobs: some collect training data, some index
pages for search, some fetch a page because a user asked. Each has its own `User-agent` token, so
it is easy to block more (or less) than you meant. This tool reads a robots.txt and shows, for
each bot below, whether the file lets it fetch `/`, and which rule decided that.

Python 3 standard library only. Nothing is fetched over the network.

## CLI

```sh
python3 audit.py examples/allow-search-block-training.txt
python3 audit.py --json examples/blanket-block.txt
python3 audit.py < robots.txt
```

To audit a live site, download its file and pipe it in:

```sh
curl -sL https://example.com/robots.txt | python3 audit.py
```

Check what the server actually returned: an HTML error page contains no rules and reads as
"all allowed".

The exit code is 0 whenever an audit completes, whatever the verdicts. It is 2 for bad arguments
or an unreadable file, so do not use the exit code alone as a CI gate; parse `--json`.

## Web

Open `index.html` in a browser, paste a robots.txt and press **Audit**. It is a single file with no
external resources, and the text stays in the page. The prefilled file is demo data.

## Bots

| Token | Purpose | Note |
| --- | --- | --- |
| GPTBot | OpenAI, training | |
| OAI-SearchBot | OpenAI, search | |
| ChatGPT-User | OpenAI, user fetch | robots.txt may not apply |
| ClaudeBot | Anthropic, training | |
| Claude-SearchBot | Anthropic, search | |
| Claude-User | Anthropic, user fetch | |
| PerplexityBot | Perplexity, search | |
| Perplexity-User | Perplexity, user fetch | generally ignores robots.txt |

Vendors can change tokens and behaviour. Check their current documentation before relying on this list.

## Matching rules

Based on [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309):

- Tokens and directive names are case-insensitive; `#` starts a comment.
- Consecutive `User-agent` lines share one group. All groups naming the same bot are merged.
- A group naming the bot replaces the `*` group entirely.
- The longest matching pattern wins; on a tie, `Allow` wins. `*` and `$` are supported.
- No matching rule means allowed. An empty `Disallow:` blocks nothing.

One leniency: a version suffix in a token (`GPTBot/1.0`) is ignored.

## Limits

- **robots.txt is not access control.** It is a request. To keep content private, use
  authentication or server-side blocking.
- User-triggered fetchers may ignore it. For them, a `BLOCKED` verdict only says what the file asks.
- Only `/` is evaluated. The tool notes when a group has rules that could treat other paths differently.
- It does not check `meta` robots tags, `X-Robots-Tag` headers, firewalls or CDN bot settings.

## Test

```sh
python3 -m unittest -v
```

One test runs the JavaScript from `index.html` under Node and compares it with the Python results.
It is skipped if Node is not installed.

## Files

- `audit.py`: CLI and parser
- `index.html`: web version
- `examples/`: allow-search-block-training, blanket-block and empty samples (demo data)
- `test_audit.py`: tests
