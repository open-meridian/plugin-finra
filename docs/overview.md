# Overview

This plugin records FINRA's Reg SHO daily short-sale volume into your
deployment's lake, read from FINRA's Query API with your firm's own FINRA API
credential. It is for anyone at your firm who reads short-selling activity: a
research page, a screen, an agent following a stock.

## What it records

One dataset, `finra_short_volume`. For each listed stock or fund a reader
wants, and each trade date, two statistics in shares:

- **short volume:** the shares sold short in regular hours, short-exempt
  sales included, as reported to FINRA's trade reporting facilities;
- **total volume:** all shares reported to those facilities.

Each figure is the sum over every FINRA facility that reported the stock that
day, the consolidated figure FINRA publishes. Each row names the FINRA answer
it was read from, kept in the plugin's storage with every facility's own
figures and the short-exempt volume.

Short-sale volume is not short interest: it counts a day's trades, not the
positions still open.

## How it decides what to read

- **When wanted:** a reader asks the lake for a record your deployment holds,
  and the plugin asks FINRA for that record's days.
- **Kept current:** a reader asking to keep a record current is asked again at
  18:30 New York each weekday, the last ten trade days each time, so FINRA's
  later corrections are recorded as new versions.
- **History:** FINRA's API keeps a rolling year. FINRA publishes a trade
  date's figures by 18:00 New York.

## Records, not symbols

The plugin answers for the records your deployment already holds. It reads a
record's ticker or symbol identifier and asks FINRA for that symbol. A record
with no symbol, with several different ones, or that isn't a stock or fund is
declined as not covered. The plugin adds no record of its own.

## What it doesn't do

- It shows no figure on its own pages, which show the connection and the
  dataset.
- It never records a zero for a day FINRA answered nothing for.
- It asks FINRA nothing without your credential.
