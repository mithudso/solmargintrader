"""Read just one named alert in a dedicated signed-in Chrome Beta layout."""

import json
import re
import subprocess

NAME = "Kraken ETHUSD daily spot 1.6.1 | one $10 entry"
TITLE = "Scalping Line | Kraken ETH daily spot v1.6.1"

# Fail closed when the tab, the loaded strategy or the selected panel changes.
# The reader never clicks, opens a site, reads account data or submits orders.
READER = """(()=>{
 const tab = document.querySelector('[data-qa-id="alerts-widget-header-tabs"] #log');
 const report = document.querySelector('[data-qa-id="backtesting"]');
 if (location.href !== TARGET || tab?.getAttribute('aria-selected') !== 'true' ||
     report?.innerText.trim() !== TITLE) return 'null';
 const rows = [...document.querySelectorAll('[data-name="alert-log-item"]')];
 if (rows.length && rows[0].parentElement.scrollTop !== 0) return 'null';
 return JSON.stringify(rows.filter(row =>
   row.querySelector(':scope > [class^="name-"]')?.textContent === NAME
 ).map(row => row.querySelector(':scope > [class^="message-"]')?.textContent)
  .filter(value => value && value.length <= 1024));
})()"""


def read(layout, *, name=NAME, title=TITLE):
    if not re.fullmatch("[A-Za-z0-9]{8,32}", layout):
        raise ValueError("bad layout")
    url = f"https://www.tradingview.com/chart/{layout}/"
    javascript = (
        READER.replace("TARGET", json.dumps(url))
        .replace("TITLE", json.dumps(title))
        .replace("NAME", json.dumps(name))
    ).replace("\n", " ")
    # Recheck location in the page as well as in AppleScript to cover navigation.
    script = f'''if application "Google Chrome Beta" is not running then return "null"
tell application "Google Chrome Beta"
 set targetTab to missing value
 repeat with w in windows
  repeat with t in tabs of w
   if (URL of t) is "{url}" then
    if targetTab is not missing value then return "null"
    set targetTab to contents of t
   end if
  end repeat
 end repeat
 if targetTab is missing value then return "null"
 return execute targetTab javascript {json.dumps(javascript, ensure_ascii=False)}
end tell'''
    output = subprocess.run(
        ["/usr/bin/osascript", "-"],
        input=script,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=8,
        check=True,
    )
    messages = json.loads(output.stdout)
    if not isinstance(messages, list) or not all(isinstance(m, str) for m in messages):
        raise ValueError("dedicated chart or Alerts Log unavailable")
    return messages
