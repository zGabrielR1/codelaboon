import unittest
from urllib.parse import urlsplit

from codelaboon import news

FEED = """<rss><channel><item><title>Free API credits</title>
<link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3a%2f%2fexample.org%2fpost&amp;mkt=en-us</link>
</item><item><title>Elsewhere</title><link>https://example.net/a?url=https%3a%2f%2fother.test</link></item></channel></rss>"""


class BingSourceTests(unittest.TestCase):
    def test_the_news_feed_is_used_not_web_search(self):
        self.assertEqual(urlsplit(news._bing_url("free AI")).path, "/news/search")

    def test_redirect_links_become_the_article(self):
        rows = news.parse_feed(FEED, "Bing", "search")
        self.assertEqual([row["url"] for row in rows],
                         ["https://example.org/post", "https://example.net/a?url=https%3a%2f%2fother.test"])


if __name__ == "__main__":
    unittest.main()
