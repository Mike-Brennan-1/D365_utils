# D365_utils

A small Python client for reading and writing Microsoft Dataverse (Dynamics 365) rows through the Web API. It signs in with an app registration and works with [Polars](https://pola.rs) DataFrames for bulk operations.

## Requirements

- Python 3.14 or later
- [Poetry](https://python-poetry.org)
- A Microsoft Entra ID app registration with a client secret, added to your Dataverse environment as an application user with a suitable security role

## Setup

```powershell
git clone https://github.com/Mike-Brennan-1/D365_utils
cd D365_utils
poetry install
Copy-Item .env.example .env
```

Then fill in `.env`:

| Variable | Required | Description |
| --- | --- | --- |
| `TENANT_ID` | Yes | Entra ID tenant ID |
| `CLIENT_ID` | Yes | App registration client ID |
| `CLIENT_SECRET` | Yes | App registration client secret |
| `CRM_URL` | Yes | Environment URL without a trailing slash, e.g. `https://yourorg.crm.dynamics.com` |
| `LOG_LEVEL` | No | `DEBUG`, `INFO`, `WARNING` or `ERROR`. Defaults to `INFO` |

Environment variables that are already set take precedence over `.env`. Never commit `.env`; it is ignored by git.

## Usage

Run these from the project folder, or open `dataverse.ipynb`.

```python
import polars as pl

from dataverse_utils import DataverseClient

client = DataverseClient()

# Query rows (follows paging links automatically)
accounts = client.list_rows(
    "accounts",
    select="accountid,name",
    filter="statecode eq 0",
    order="name asc",
)

# Get one row
account = client.get_row_by_id("accounts", "<account-guid>", select="name")

# Create a row and get its GUID
new_id = client.add_row("accounts", {"name": "Contoso"})

# Update a row
client.update_row("accounts", new_id, {"telephone1": "01234 567890"})
```

### Bulk operations

DataFrame column names must match Dataverse field names.

```python
# Create rows; returns their GUIDs
ids = client.add_multiple(
    set_name="accounts",
    logical_name="account",
    df=pl.DataFrame({"name": ["Contoso", "Fabrikam"]}),
)

# Update rows, using the other columns as the fields to update
client.update_multiple(
    set_name="accounts",
    logical_name="account",
    df=pl.DataFrame({"accountid": ids, "telephone1": ["01234 111111", "01234 222222"]}),
    guid_col="accountid",
)
```

`update_multiple` can also apply one fixed `payload` to every row, or choose a payload per row with `payload_map` and `payload_map_key`.

Rows are sent in batches of 500 by default (`batch_size`). If a batch fails, the error is raised and later batches are not sent, but earlier batches have already been saved.

## Methods

| Method | Purpose |
| --- | --- |
| `list_rows` | Query rows with optional select, filter, expand, order and limit |
| `get_row_by_id` | Get one row by GUID |
| `add_row` | Create one row |
| `add_multiple` | Create rows in bulk from a DataFrame |
| `update_row` | Update one row |
| `update_multiple` | Update rows in bulk from a DataFrame |

The client signs in on the first request. If the token expires, it refreshes it and retries the request once. Failed requests raise `requests.HTTPError`.
