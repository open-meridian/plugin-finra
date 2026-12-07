# Troubleshooting

## Waiting for the FINRA credential

The client ID or the client secret is missing, so the plugin asks FINRA
nothing. The status names which. Set both in the Settings form.

## Not answering

FINRA could not be reached, or refused. A 401 means FINRA refused the
credential: check the client ID and secret. A 429 means too many requests:
the plugin pauses on its own and carries on when FINRA lets it.

## Not covered

The wanted record has no single US symbol: it carries no ticker or symbol
identifier, carries several different ones, or isn't a stock or fund. The
Symbols tab says which. Correct the record's identifiers and ask again.

## Beyond history

FINRA's API keeps a rolling year of trade dates. Earlier days are declined.

## Nothing for today

FINRA publishes a trade date's figures by 18:00 New York. Before then a want
of today records nothing and declines nothing.
