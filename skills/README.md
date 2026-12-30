# skills/

This directory contains four project skills and a snapshot of their trading reference.

## Why a copy lives here

The live skills are installed at `~/.claude/skills/`, which is outside this repository and not
version-controlled. Several of this project's research documents cite them as the source of a
method or a convention — `research/papers/RANKED_LISTS.md` on CPCV and PBO, the strategy cards on
signal definitions, `backtester/core/fetch_minutes.py` on the venue/universe reasoning. A citation
to a file that only exists on one machine is not a citation, so the copy is here to make those
references resolvable and to record which version of the guidance a result was produced under.

## Which copy to edit

The installed trading-and-investing skill is authoritative. Update its snapshot here
after a source change. The project maintains five-minute-signal and coin-strategy-fit
in this checkout. Check the installed path before syncing. A separate installation
can differ from the checkout, and copying it back can overwrite local edits.

## What is here

`trading-and-investing/` — the foundation-and-hub skill for markets and active trading, plus its
`references/` spokes. Educational material only, **not financial advice**; every reference carries
its own disclaimer and its own cited primary sources (SEC, FINRA, CFTC, OCC, Cboe, CME, IRS, BIS).

[five-minute-signal](five-minute-signal/SKILL.md) explains the compound five-minute
UP / DOWN / FLAT call, its blocking gates and its historical and prospective evidence.

[coin-strategy-fit](coin-strategy-fit/SKILL.md) compares cached spot grid, averaging-down
DCA and scheduled purchase simulations. Its launcher must resolve to this checkout.

[position-news](position-news/SKILL.md) checks financial and crypto feed health and manages subscriptions.
[news-exit-review](news-exit-review/SKILL.md) explains an individual Perps decision and its settlement evidence.
The collector and Perps worker handle routine operation without an interactive model.

Five-minute-signal and coin-strategy-fit include functional cases and a trigger corpus. The trigger
labels describe expected routing. Only an observed invocation can establish which
skill a client loaded.
