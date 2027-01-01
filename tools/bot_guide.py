#!/usr/bin/env python3
"""battlelab.tv/bots/guide, made from docs/bot-api.md (deploy/web.sh):
    tools/bot_guide.py OUTDIR     writes OUTDIR/bots/guide.html, and the guide's Python bot as OUTDIR/bots/guide/bot.py
and the guide as Markdown for coding agents, OUTDIR/bots/guide.md, which web/llms.txt sends them to.

The Markdown it knows is what the guide uses: # headings, paragraphs, lists, tables, fenced and indented code, `code`,
**bold**, *emphasis* and [links](url). Raw HTML is shown as text. Anything else that would come out wrong (a quote, an
image, a reference link, a rule), a link to a heading or a file that isn't there, and an unclosed fence stop the build."""
import html, os.path, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
GUIDE = "docs/bot-api.md"
REPO = "https://github.com/collinjackson/battle-lab"
RENAMED = {"private-bots": ("sealed-bots",)}     # a heading's anchor: those it had before, which links from elsewhere still use

ITEM = re.compile(r"( {0,3})([-*+]|\d{1,9}[.)])( +)(\S.*)")
HEADING = re.compile(r"(#{1,6}) +(.*?)(?: +#+)? *")
FENCE = re.compile(r"( {0,3})(`{3,}|~{3,}) *([\w+-]*) *")
DELIMITER = re.compile(r" *\|? *:?-+:? *(\| *:?-+:? *)*\|? *")
UNKNOWN = re.compile(r" {0,3}(>|!\[|\[[^\]]*\]:|(-{3,}|\*{3,}|_{3,}|={3,}) *$)")


class Guide:
    def __init__(self, text, source=GUIDE):
        self.source, self.headings, self.anchors, self.links, self.python = source, [], {}, [], []
        self.body = self.blocks(text.expandtabs(4).split("\n"))
        for link in self.links:
            if link not in self.anchors:
                raise ValueError(f"{source}: no heading for the link #{link}")

    # Blocks

    def blocks(self, lines, tight=False):
        out, i = [], 0
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                i += 1
            elif m := FENCE.fullmatch(line):
                end = next((j for j in range(i + 1, len(lines)) if lines[j].strip().startswith(m[2]) and not lines[j].strip().strip(m[2][0])), None)
                if end is None:
                    raise ValueError(f"{self.source}: a code block is not closed: {line}")
                out.append(self.code([x[min(len(m[1]), len(x) - len(x.lstrip(" "))):] for x in lines[i + 1:end]], m[3]))
                i = end + 1
            elif line.startswith("    "):
                j = i
                while j < len(lines) and (lines[j].startswith("    ") or not lines[j].strip()):
                    j += 1
                code = [x[4:] for x in lines[i:j]]
                while not code[-1]:
                    code.pop()
                out.append(self.code(code, ""))
                i = j
            elif m := HEADING.fullmatch(line):
                out.append(self.heading(len(m[1]), m[2]))
                i += 1
            elif "|" in line and i + 1 < len(lines) and DELIMITER.fullmatch(lines[i + 1]) and "-" in lines[i + 1]:
                i = self.table(lines, i, out)
            elif ITEM.fullmatch(line):
                i = self.list(lines, i, out)
            elif UNKNOWN.match(line):
                raise ValueError(f"{self.source}: tools/bot_guide.py can't render this line: {line}")
            else:
                j = i + 1
                while j < len(lines) and lines[j].strip() and not self.starts(lines[j]):
                    j += 1
                if j < len(lines) and re.fullmatch(r" {0,3}(=+|-+) *", lines[j]):
                    raise ValueError(f"{self.source}: write this heading with #: {line}")
                text = self.inline("\n".join(x.strip() for x in lines[i:j]))
                out.append(text if tight else f"<p>{text}</p>")
                i = j
        return "\n".join(out)

    def starts(self, line):
        """Whether a line ends the paragraph above it."""
        return bool(HEADING.fullmatch(line) or FENCE.fullmatch(line) or ITEM.fullmatch(line) or UNKNOWN.match(line))

    def code(self, lines, language):
        text = "\n".join(lines) + "\n"
        if language == "python":
            self.python.append(text)
        cls = f' class="language-{language}"' if language else ""
        return f'<pre tabindex="0"><code{cls}>{html.escape(text, quote=False)}</code></pre>'

    def heading(self, level, text):
        inner = self.inline(text)
        # GitHub's anchor: the heading's text in lower case, without punctuation, a dash for each space.
        slug = re.sub(r"[^\w\- ]", "", html.unescape(re.sub(r"<[^>]*>", "", inner)).lower()).replace(" ", "-")
        n, anchor = self.anchors.get(slug, 0), slug
        while anchor in self.anchors:
            n += 1
            anchor = f"{slug}-{n}"
        self.anchors[slug] = n
        self.anchors.setdefault(anchor, 0)
        was = [x for x in RENAMED.get(anchor, ()) if x not in self.anchors]
        self.anchors.update(dict.fromkeys(was, 0))
        self.headings.append((level, anchor, inner))
        return "".join(f'<span id="{x}"></span>' for x in was) + f'<h{level} id="{anchor}">{inner}</h{level}>'

    def table(self, lines, i, out):
        def cells(line):
            line = re.sub(r"^\||(?<!\\)\|$", "", line.strip())
            return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]

        head = cells(lines[i])
        if len(cells(lines[i + 1])) != len(head):
            raise ValueError(f"{self.source}: a table's columns don't match: {lines[i]}")
        j, rows = i + 2, []
        while j < len(lines) and "|" in lines[j] and lines[j].strip():
            rows.append((cells(lines[j]) + [""] * len(head))[:len(head)])
            j += 1
        row = lambda tag, r: "<tr>" + "".join(f"<{tag}>{self.inline(c)}</{tag}>" for c in r) + "</tr>"
        thead = f"<thead>{row('th', head)}</thead>" if any(head) else ""
        out.append(f'<div class="scroll" tabindex="0"><table>{thead}<tbody>{"".join(row("td", r) for r in rows)}</tbody></table></div>')
        return j

    def list(self, lines, i, out):
        first = ITEM.fullmatch(lines[i])
        ordered, items, loose, gap = first[2][0].isdigit(), [], False, False
        while i < len(lines) and (m := ITEM.fullmatch(lines[i])) and m[2][0].isdigit() == ordered and len(m[1]) == len(first[1]):
            loose = loose or gap
            indent, item, gap = len(m[1] + m[2] + m[3]), [m[4]], False
            i += 1
            while i < len(lines):
                line = lines[i]
                if not line.strip():
                    gap = True
                    item.append("")
                elif len(line) - len(line.lstrip(" ")) >= indent:
                    loose, gap = loose or gap, False
                    item.append(line[indent:])
                elif not gap and not self.starts(line):      # a paragraph line that wasn't indented
                    item.append(line)
                else:
                    break
                i += 1
            items.append(item)
        tag, start = ("ol", int(first[2][:-1])) if ordered else ("ul", 1)
        body = "".join(f"<li>{self.blocks(x, tight=not loose)}</li>" for x in items)
        out.append(f'<{tag}{f" start={chr(34)}{start}{chr(34)}" if start != 1 else ""}>{body}</{tag}>')
        return i

    # Inline

    def inline(self, text):
        kept = []

        def keep(made):
            kept.append(made)
            return f"\0{len(kept) - 1}\0"

        def code(m):
            s = m[2].replace("\n", " ")
            if s[:1] == s[-1:] == " " and s.strip():
                s = s[1:-1]
            return keep(f"<code>{html.escape(s, quote=False)}</code>")

        def styled(s):
            s = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<strong>\1</strong>", s, flags=re.S)
            return re.sub(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])", r"<em>\1</em>", s, flags=re.S)

        def link(m):
            if m[0].startswith("!"):
                raise ValueError(f"{self.source}: tools/bot_guide.py can't show images: {m[0]}")
            return keep(f'<a href="{html.escape(self.href(html.unescape(m[2])))}">{styled(m[1])}</a>')

        text = re.sub(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", code, text, flags=re.S)
        text = re.sub(r"\\([!-/:-@\[-`{-~])", lambda m: keep(html.escape(m[1])), text)
        text = html.escape(text, quote=False)
        text = re.sub(r"!?\[((?:[^\[\]])*)\]\(([^()\s]+)\)", link, text)
        if re.search(r"\]\[|\]\(", text):
            raise ValueError(f"{self.source}: tools/bot_guide.py can't read a link in: {text[:80]}")
        text = re.sub(r"https?://[^\s<\0]+[^\s<\0.,;:!?)\"']", lambda m: keep(f'<a href="{m[0]}">{m[0]}</a>'), text)
        text = styled(text)
        while "\0" in text:
            text = re.sub(r"\0(\d+)\0", lambda m: kept[int(m[1])], text)
        return text

    def href(self, url):
        """A link as the page needs it: a file in the repo is on GitHub."""
        if url.startswith("#"):
            self.links.append(url[1:])
            return url
        if re.match(r"(?i)https?://|mailto:", url):
            return url
        if re.match(r"[a-z][a-z0-9+.-]*:|//", url, re.I):
            raise ValueError(f"{self.source}: not a link this page takes: {url}")
        path, mark, anchor = url.partition("#")
        folder = ROOT if path.startswith("/") else ROOT / os.path.dirname(self.source)
        path = os.path.relpath(os.path.normpath(folder / path.lstrip("/")), ROOT)
        if path.startswith("..") or not (ROOT / path).exists():
            raise ValueError(f"{self.source}: a link to a file that isn't in the repo: {url}")
        return f"{REPO}/{'tree' if (ROOT / path).is_dir() else 'blob'}/main/{path}{mark}{anchor}"


def page(guide, template):
    body = guide.body
    if guide.python:      # the whole bot: also a file of its own
        longest = max(guide.python, key=len)
        block = f'<pre tabindex="0"><code class="language-python">{html.escape(longest, quote=False)}</code></pre>'
        body = body.replace(block, f'<p><a href="/bots/guide/bot.py" download="bot.py">Download bot.py</a></p>\n{block}', 1)
    sections = "".join(f'<li><a href="#{a}">{re.sub(r"</?a[^>]*>", "", t)}</a></li>' for level, a, t in guide.headings if level == 2)
    contents = f'<nav class="contents" aria-label="Contents"><ul>{sections}</ul></nav>\n' if sections else ""
    at = body.find("<h2 ")
    body = body[:at] + contents + body[at:] if at >= 0 else body
    body = body.replace("</h1>", '</h1>\n<p class="source">For a coding agent: <a href="/llms.txt">battlelab.tv/llms.txt</a>, and this guide as Markdown, <a href="/bots/guide.md">battlelab.tv/bots/guide.md</a>.</p>', 1)
    body += f'\n<p class="source"><a href="{REPO}/blob/main/{guide.source}">Also on GitHub</a></p>'
    return template.replace("<!-- guide -->", body, 1)


def markdown(guide, text):
    """The guide's own text, with its links as the page has them: a file in the repo is on GitHub, and a heading is on the page. Code stays as it is."""
    fence, lines = False, []
    for line in text.split("\n"):
        fence ^= line.startswith("```")
        lines.append(line if fence or line.startswith("    ") else re.sub(r"(?<=\]\()([^()\s]+)(?=\))", lambda m: m[0] if m[0].startswith("#") else guide.href(m[0]), line))
    return "\n".join(lines)


def build(out, source=GUIDE):
    text = (ROOT / source).read_text(encoding="utf-8")
    guide = Guide(text, source)
    folder = pathlib.Path(out) / "bots"
    (folder / "guide").mkdir(parents=True, exist_ok=True)
    (folder / "guide.html").write_text(page(guide, (ROOT / "web/bot-guide.html").read_text(encoding="utf-8")), encoding="utf-8")
    plain = markdown(guide, text)
    (folder / "guide.md").write_text(plain, encoding="utf-8")
    if guide.python:
        (folder / "guide" / "bot.py").write_text(max(guide.python, key=len), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: tools/bot_guide.py OUTDIR [SOURCE.md]")
    try:
        build(*sys.argv[1:])
    except ValueError as e:
        sys.exit(f"bot_guide.py: {e}")
