"""Web pages and web search through Gorilla.Web and the browsers already installed (plan items P3, P3b).

    fieldkit web browsers [--json]                       every installed browser, its engine and how it is driven
    fieldkit web fetch URL [--browser auto|gorilla-web|NAME] [--engine chromium|gecko|webkit] [--timeout S] [--json]
    fieldkit web more CURSOR [--max-tokens N] [--json]   next slice of a saved Gorilla.Web document
    fieldkit web download URL --output FILE [--json]     download a file via Gorilla.Web and verify its SHA-256
    fieldkit web search QUERY [--engine NAME] [-n N] [--json]
    fieldkit web doctor [--json]                         what cannot be driven, and the one step that would fix it

`auto` reads the page with the evidence fetcher first (robots.txt obeyed, private addresses refused) and tries
Gorilla.Web (QuickJS sandboxed) or an installed browser when blocked or empty (rule.py). Drivers (drivers.py, standard
library only): Chromium family `--headless --dump-dom`; Gecko (Firefox 129+, Gorilla Firefox, LibreWolf, Waterfox)
WebDriver BiDi over a small websocket client (wsclient.py); Safari through safaridriver.
"""
