# FINRA plugin

An [Open Meridian](https://github.com/open-meridian) data plugin that records
FINRA's Reg SHO daily short-sale volume into a deployment's lake, read from
FINRA's Query API with your firm's own FINRA API credential.

- **One dataset, `finra_short_volume`:** each wanted stock's or fund's short
  volume and total volume per trade date, in shares, summed over FINRA's
  reporting facilities.
- **Answers for your records:** it reads a record's ticker or symbol and asks
  FINRA for it; it adds no record of its own.
- **Kept current:** a standing want is asked again each weekday evening, so
  FINRA's later corrections land as new versions.
- **Traceable:** every row names the FINRA answer it was read from, kept in
  the plugin's storage with each facility's figures.

It shows no figure on its own pages, which show its connection and its
dataset. What it may publish and read comes from the role `pyproject.toml`
declares, `data`, once a deployment admin approves it.

## Use it

    meridian plugin upload
    meridian plugin launch finra 0.1.0 --instance finra

Then, in the dashboard: set **FINRA API client ID** and **FINRA API client
secret** (from developer.finra.org); license `finra:finra_short_volume` on
**Data sources**; and entitle the plugins that read it.
[docs/setup.md](docs/setup.md) walks through each step.

## Develop it

    pip install -e '.[dev]'
    python -m pytest
    meridian plugin check --verified --run-tests

The tests run offline against FINRA answers committed under
`src/finra/responses/`; nothing in the tests or CI calls FINRA. With the
**Sample data** setting on, a development deployment runs on the same
answers. `make ci-local` runs lint, the tests, the plugin check and the image
in containers.

| Module | What it does |
|---|---|
| `api.py` | FINRA's token and data requests, and the committed stand-in |
| `limits.py` | the request pace and the pause after a refusal |
| `feed.py` | wanted records to symbols, FINRA's rows to statistics, standing wants |
| `raw.py` | FINRA's answers as received, and their window |
| `settings.py`, `declared.py` | the settings and the dataset's declaration |
| `page.py`, `records.py`, `templates/` | the Connection and Datasets pages, and their tools |

`AGENTS.md` is for coding agents working on the plugin.

## Licence

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Not affiliated with
or endorsed by FINRA.
