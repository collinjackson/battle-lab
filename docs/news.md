# The news page

[battlelab.tv/news](https://battlelab.tv/news): short dated posts, each at its own address, with an Atom feed at
`/news/feed.xml`. The posts and their pictures aren't in this repo. They are in Battle Lab's private bucket, under
`battle-lab/news/`. `deploy/web.sh` reads them and `tools/news.mjs` turns them into plain pages at each web deploy.

## Add or change a post

```
node tools/news-post.mjs get         # the posts, into var/news (not committed)
                                     # write var/news/YYYY-MM-DD-some-title.md, or edit one
node tools/news-post.mjs preview     # how it will look, on this computer only
node tools/news-post.mjs save        # checks it and puts it in the bucket
LIBAW=... deploy/web.sh              # publishes it
```

**A saved post goes out with the next web deploy, whoever runs it.** So save one only when it may be published.

The address of `2027-01-31-some-title.md` is `/news/some-title`:

```
---
title: Some title
kind: Update
summary: One line, under the title on /news and in link previews.
time: 18:00
---
Text. A paragraph ends at a blank line.

![What the picture shows](/news/img/some-picture.png)
```

- **kind** is `Update` or `Experiment`. **time** (UTC) is optional: it orders posts of the same day.
- **Text:** paragraphs, `## ` headings, `- ` lists, `**bold**`, `*italic*`, `` `code` ``, code blocks between lines of three backquotes
  (no blank line inside), and links to `https://` addresses or this site's pages (`/stats`). HTML is shown as text.
- **Badges:** `:private:`, `:webassembly:`, `:proofs:`, `:committed:` and `:github:` show a bot's badges, as in the League.
- **Pictures** go in `var/news/img/`, as PNGs of 1200x630. A post's first picture is its preview on Discord. Use a chart or a
  screenshot of the page it's about, without AWBW's art. `[![What it shows](/news/img/some-picture.png)](/league)` links it.
- **The address is for good.** The title, text and date can change after a post is out; the name after the date can't. `published.json`
  in the bucket lists every address that was live, and a save or a deploy without one of them stops. `deploy/web.sh` adds new ones after it has deployed.

`save` refuses if someone else has changed the news since your `get`. Move `var/news` away, `get` again and make your change there.

## Undo a change

`node tools/news-post.mjs log` lists the changes, and `node tools/news-post.mjs undo` takes back the last one (`undo CHANGE`: that one and all
after it). Then deploy. The copy before every change is kept. Undoing an undo brings the change back. A post that was live can be edited, but not taken away.

## When a deploy stops

`web.sh` needs the gcloud sign-in that it uses for the relay's address, and nothing else. It stops before the deploy if the bucket can't be read, if a post or
picture is missing or isn't the one that was saved, or if a published address is gone. It never publishes the site without the news.

For a folder in place of the bucket, set `NEWS_STORE=/some/folder` and run `node tools/news-post.mjs init` once. `NEWS_DIR` is another place than `var/news`.
