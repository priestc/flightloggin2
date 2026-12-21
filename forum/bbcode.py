"""
BBCode to HTML for forum posts.

The text is HTML-escaped first, so the only markup that can reach the page is
what the tags below produce. Supported:

    [b] [i] [u] [s]  [quote] [quote="name"]  [code]  [url] [url=...]  [list] [*]

Links must be http(s) and get rel="nofollow ugc". Bare URLs are linked too,
except in guest posts (links in guest posts are refused by the form anyway).
"""
import re

from django.utils.html import escape, urlize
from django.utils.safestring import mark_safe

SIMPLE = {'b': 'strong', 'i': 'em', 'u': 'u', 's': 's'}

_code_re = re.compile(r'\[code\](.*?)\[/code\]', re.S | re.I)
_quote_re = re.compile(r'\[quote(?:=(?:&quot;|&#x27;)?(.{1,40}?)(?:&quot;|&#x27;)?)?\]'
                       r'(.*?)\[/quote\]', re.S | re.I)
_url_re = re.compile(r'\[url\](https?://[^\s\[\]"<>]+?)\[/url\]', re.I)
_url_named_re = re.compile(r'\[url=(https?://[^\s\[\]"<>]+?)\](.*?)\[/url\]', re.S | re.I)
_list_re = re.compile(r'\[list\](.*?)\[/list\]', re.S | re.I)
_placeholder_re = re.compile(r'\x00(\d+)\x00')


def _link(url, text):
    return '<a href="%s" rel="nofollow ugc noopener" target="_blank">%s</a>' % (url, text)


def _list(match):
    items = [i.strip() for i in re.split(r'\[\*\]', match.group(1)) if i.strip()]
    return '<ul>%s</ul>' % ''.join('<li>%s</li>' % i for i in items)


def render(text, linkify=True):
    text = escape(text.replace('\r\n', '\n').replace('\x00', ''))

    # pull [code] blocks out first so nothing inside them is formatted
    stash = []

    def keep(html):
        stash.append(html)
        return '\x00%d\x00' % (len(stash) - 1)

    text = _code_re.sub(lambda m: keep('<pre class="bbcode-code">%s</pre>'
                                       % m.group(1).strip('\n')), text)

    # links become placeholders too, so urlize below doesn't touch them
    text = _url_named_re.sub(lambda m: keep(_link(m.group(1), m.group(2))), text)
    text = _url_re.sub(lambda m: keep(_link(m.group(1), m.group(1))), text)

    if linkify:
        text = urlize(text, nofollow=True, autoescape=False)

    for tag, html in SIMPLE.items():
        text = re.sub(r'\[%s\](.*?)\[/%s\]' % (tag, tag),
                      r'<%s>\1</%s>' % (html, html), text, flags=re.S | re.I)

    text = _list_re.sub(_list, text)

    # innermost quotes first, so nested quotes work
    for _ in range(10):
        new = _quote_re.sub(lambda m: '<blockquote>%s%s</blockquote>' % (
            '<cite>%s wrote:</cite>' % m.group(1) if m.group(1) else '',
            m.group(2).strip('\n')), text)
        if new == text:
            break
        text = new

    text = text.replace('\n', '<br>\n')
    # no <br> right inside block elements
    text = re.sub(r'(<(?:/?blockquote|/?ul|/li|/?pre[^>]*)>)<br>\n', r'\1\n', text)

    text = _placeholder_re.sub(lambda m: stash[int(m.group(1))], text)
    return mark_safe(text)


def quote(post):
    """BBCode to prefill a reply that quotes `post`."""
    name = post.author_name.replace('"', '')
    return '[quote="%s"]%s[/quote]\n' % (name, post.body.strip())


def has_link(text):
    return bool(re.search(r'(https?://|www\.|\[url)', text, re.I))
