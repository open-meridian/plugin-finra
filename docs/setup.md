# Setup

## Before launching

Register for a FINRA API credential at developer.finra.org. A Public
credential is enough. FINRA issues a client ID and a client secret. They are
your firm's own: don't share them with another firm.

Launch the plugin and approve its one role, `data` (a data plugin).

## Settings

In the dashboard's Settings form:

- **FINRA API client ID** and **FINRA API client secret**, both required.
  While either is missing the plugin asks FINRA nothing, Connection says
  **No key**, and the plugin's status names the setting. The secret is never
  shown again once saved.
- **Raw responses window** and **past the window**: how long FINRA's answers
  are kept in the plugin's storage, ten years by default, and whether they
  are then archived, kept or deleted.
- **Sample data**, on a deployment installed for development only: three
  fictitious symbols over twenty trade days, committed with the plugin, in
  place of FINRA. Runs without the credential.

## Its dataset

On the deployment's **Data sources** page (deployment admins):

1. **License** `<instance>:finra_short_volume`. It describes FINRA's terms in
   words (see Terms) and declares no licence of its own. Set one that records
   how your firm's use fits FINRA's terms, with a note saying why.
2. **Entitle** each plugin that reads short volume.

## The records

Each figure is recorded against the record a reader wanted. The Datasets
page's **Symbols** tab shows each wanted record, the symbol it was asked as,
or why none, and the last trade date recorded.
