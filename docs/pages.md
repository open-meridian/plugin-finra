# Pages

Both pages are the data role's, the same on every data plugin, under
**Manage**, for the plugin's admins. Neither shows a figure. Each is also a
read tool on the deployment's MCP, answering what the page shows, under the
same names on every data plugin.

## Connection (`read_connection`)

How the plugin reaches FINRA:

- the head's status: ready, answering, waiting for the credential, not
  answering, or wanted records not covered;
- **Key:** the mode (Live, Sample data or No key), whether the client ID and
  secret are set (never their values), and **FINRA**: whether a token is held
  (set or not set, never the token), the last call, its status and the last
  error;
- **Limits and use:** FINRA's limit, the pace the plugin keeps, and how many
  requests FINRA refused.

## Datasets (`read_datasets`)

What the plugin serves, in tabs, one at a time:

- **Served:** `finra_short_volume` as the catalogue lists it, whether a
  deployment admin has licensed it, and the rows recorded and declined;
- **Wants:** what readers have asked the lake for, and how each was answered;
- **Symbols:** each wanted record, searchable, with the symbol it was asked
  as or why none, and the last trade date recorded;
- **Terms:** FINRA's terms, as the dataset declares them.
