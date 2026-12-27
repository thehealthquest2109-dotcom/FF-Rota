# Browser tests
    python3 tests/make_test_site.py /tmp/ff-test     # made-up shifts and throwaway codes, never real ones
    cd /tmp/ff-test && python3 -m http.server 8765 &
    cd /tmp/ff-test && python3 tests/browser_suite.py        # or add: oracle | layout | rest, to run the parts side by side
The HACCP checks need a second server, `node tests/haccp_server.js 8766 &`, then `python3 tests/checks_suite.py` and `python3 tests/stock_suite.py`. Nothing goes to Google.
Needs playwright and Chrome (set CHROME to its path).
Checks who-is-on-shift against an independent calculation for every day and time, layout at 320/375/430px, that nothing about
staff is readable without a code, right and wrong codes, sign-out, a leaver's code being cancelled, manager-only cards,
offline use, midnight rollover, holiday expiry and opening-hours edges.
