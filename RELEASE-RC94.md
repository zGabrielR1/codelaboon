# Codelaboon 1.0.0rc94

## Firefox support

Browser chat no longer needs Chrome. Without a Chrome-family browser, Codelaboon uses Firefox, LibreWolf, Waterfox, Floorp or Zen over WebDriver BiDi, with its own profile per site.

    codelaboon muse-browser login
    codelaboon muse-browser test

`CODELABOON_BROWSER=firefox` prefers Firefox even when Chrome is installed. Each engine needs its own sign-in.

Safari is not supported: it has no headless mode.

## Not verified

- Tested with headless Firefox on Windows against a local mock page, not against a live website or a Firefox fork.
- Sites can see that Firefox is under automation and may show a verification check. Codelaboon does not hide it or bypass it; use `CODELABOON_BROWSER_HEADLESS=0` to answer by hand.
