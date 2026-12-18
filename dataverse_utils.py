from config import load_env, setup_logger
import polars as pl
import requests
from requests.exceptions import HTTPError

log = setup_logger(__name__)

class DataverseClient:
    """
    Client for authenticating with and interacting with Microsoft Dataverse.

    Uses OAuth 2.0 client credentials to authenticate against Microsoft Entra ID and provides methods for retrieving and updating Dataverse rows through the Web API.

    Args:
        env: Configuration dictionary containing the Dataverse connection settings. Expected keys are ``CLIENT_ID``, ``CLIENT_SECRET``, ``TENANT_ID``, and ``CRM_URL``. Loaded from the environment or a ``.env`` file if omitted.
    """
    def __init__(
            self,
            env : dict | None = None
            ):

        if env is None:
            env = load_env()

        self.env = env

        self.client_id = env.get("CLIENT_ID", "")
        self.client_secret = env.get("CLIENT_SECRET", "")
        self.tenant_id = env.get("TENANT_ID", "")
        self.crm_url = env.get("CRM_URL", "")

        self.access_token = None
        self.headers = None

    def authenticate(self):
            """
            Fetch and store an access token and auth headers.
            """
    
            log.debug("Authenticating with Dataverse.")

            token_url = f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/token"
    
            token_data = {
                "grant_type" : "client_credentials",
                "client_id" : self.client_id,
                "client_secret" : self.client_secret,
                "resource" : self.crm_url
            }
    
            response = requests.post(token_url, data = token_data)
            response.raise_for_status()
    
            self.access_token = response.json()["access_token"]
    
            self.headers = {
                "Authorization" : f"Bearer {self.access_token}",
                "Accept" : "application/json",
                "OData-MaxVersion" : "4.0",
                "OData-Version" : "4.0",
                "Prefer" : 'odata.include-annotations="OData.Community.Display.V1.FormattedValue"'
            }
    
            log.info("Authenticated with Dataverse.")
            
            return self.headers

    def get_row_by_id(
        self,
        table  : str,
        row_id : str,
        select : str | None = None,
        expand : str | None = None,
    ) -> dict:
        """Retrieve a single row from a Dataverse table by its GUID.

        Args:
            table: Logical name of the Dataverse table.
            row_id: GUID of the row to retrieve.
            select: Comma-separated list of columns to return.
            expand: OData ``$expand`` expression for related entities.

        Returns:
            A dictionary containing the requested Dataverse row.

        Raises:
            requests.HTTPError: If the Dataverse request fails.
        """
        if not self.headers:
            self.authenticate()

        params = []

        if select:
            params.append(f"$select={select}")

        if expand:
            params.append(f"$expand={expand}")

        url = f"{self.crm_url}/api/data/v9.2/{table}({row_id})"

        if params:
            url += "?" + "&".join(params)

        log.debug(
            "Retrieving row '%s' from Dataverse table '%s'.",
            row_id,
            table,
        )

        try:
            response = requests.get(
                url,
                headers = self.headers,
            )
            response.raise_for_status()

        except HTTPError:
            if response.status_code == 401:
                log.warning(
                    "Dataverse authentication expired while retrieving "
                    "row '%s' from '%s'. Refreshing token and retrying.",
                    row_id,
                    table,
                )

                self.authenticate()

                response = requests.get(
                    url,
                    headers=self.headers,
                )
                response.raise_for_status()

            else:
                log.error(
                    "Failed to retrieve row '%s' from Dataverse table '%s' "
                    "(HTTP %s).",
                    row_id,
                    table,
                    response.status_code,
                )
                raise

        row = response.json()

        log.debug(
            "Successfully retrieved row '%s' from '%s'.",
            row_id,
            table,
        )

        return row

    def list_rows(
        self,
        table: str,
        select: str | None = None,
        filter: str | None = None,
        limit: int | None = None,
        expand: str | None = None,
        order: str | None = None
    ) -> list[dict]:
            
            """
        Query rows from a Dataverse table or load dummy data from JSON.

        Builds an OData query string and fetches rows from Dataverse,
        following paging links if necessary.

        Parameters:
            table (str): Name of the Dataverse table to query.
            select (str | None, optional): Comma-separated columns to return. Defaults to None.
            filter (str | None, optional): OData $filter string to filter results. Defaults to None.
            limit (int | None, optional): Maximum number of rows to return. Defaults to None.
            expand (str | None, optional): OData $expand string for related entities. Defaults to None.
            order (str | None, optional): OData $orderby string, e.g. "createdon desc". Defaults to None.

        Returns:
            list[dict]: List of rows as dictionaries.
        """


            if not self.headers:
                self.authenticate()

            params = []
            if select:
                params.append(f"$select={select}")
            if filter:
                params.append(f"$filter={filter}")
            if expand:
                params.append(f"$expand={expand}")
            if limit:
                params.append(f"$top={limit}")
            if order:
                params.append(f"$orderby={order}")

            url = f"{self.crm_url}/api/data/v9.2/{table}"
            if params:
                url += "?" + "&".join(params)


            all_rows = []

            while url:
                try:
                    response = requests.get(url, headers=self.headers)
                    response.raise_for_status()
                except HTTPError:
                    if response.status_code == 401:
                        log.warning(
                            "Dataverse authentication expired while listing "
                            "rows from '%s'. Refreshing token and retrying.",
                            table,
                        )
                        self.authenticate()
                        response = requests.get(url, headers=self.headers)
                        response.raise_for_status()
                    else:
                        log.error(
                            "Failed to list rows from Dataverse table '%s' "
                            "(HTTP %s).",
                            table,
                            response.status_code,
                        )
                        raise


                data = response.json()
                rows = data.get("value", [])
                all_rows.extend(rows)

                # Follow link to next page if present
                url = data.get("@odata.nextLink")

            log.debug("Retrieved %s rows from '%s'.", len(all_rows), table)

            return all_rows
        
    def update_row(
        self,
        table : str,
        row_id : str,
        payload : dict[str, object],
    ) -> bool:
        """Update a Dataverse row.

        Args:
            table: Logical name of the Dataverse table.
            row_id: GUID of the row to update.
            payload: Dictionary containing the columns and values to update.

        Returns:
            ``True`` if the row was updated successfully.

        Raises:
            requests.HTTPError: If the update fails after retrying an expired
                authentication token.
        """
        if not self.headers:
            self.authenticate()

        url = f"{self.crm_url}/api/data/v9.2/{table}({row_id})"

        log.debug(
            "Updating row '%s' on Dataverse table '%s'.",
            row_id,
            table,
        )

        response = requests.patch(
            url,
            headers = self.headers,
            json = payload,
        )

        if response.status_code == 401:
            log.warning(
                "Dataverse authentication expired while updating "
                "row '%s' on table '%s'. Refreshing token and retrying.",
                row_id,
                table,
            )

            self.authenticate()

            response = requests.patch(
                url,
                headers = self.headers,
                json = payload,
            )

        try:
            response.raise_for_status()
        except HTTPError:
            log.error(
                "Failed to update row '%s' on Dataverse table '%s' "
                "(HTTP %s).",
                row_id,
                table,
                response.status_code,
            )
            raise

        log.debug(
            "Successfully updated row '%s' on Dataverse table '%s'.",
            row_id,
            table,
        )

        return True

    def update_multiple(
        self,
        set_name: str,
        logical_name: str,
        df: pl.DataFrame,
        guid_col: str,
        payload: dict[str, object] | None = None,
        payload_map: dict[str, dict[str, object]] | None = None,
        payload_map_key: str | None = None,
        batch_size: int = 500,
    ) -> None:
        """Update multiple Dataverse rows using the UpdateMultiple operation.

        Rows are submitted to Dataverse in batches. Each row is constructed using
        the supplied entity logical name and GUID column.

        A fixed ``payload`` can be supplied when the same Dataverse fields and
        values should be applied to every row. Alternatively, ``payload_map`` can
        be supplied when the payload varies between rows. If neither is
        supplied, every DataFrame column other than ``guid_col`` is treated as a
        Dataverse field, so column names must match the Dataverse logical (or
        ``@odata.bind``) field names. At most one of ``payload`` or
        ``payload_map`` may be provided.

        If Dataverse returns HTTP 401, the authentication token is refreshed and
        the failed request is retried once.

        Args:
            set_name: Dataverse entity set name used in the Web API endpoint.
                For example, ``contacts`` or ``accounts``.
            logical_name: Dataverse entity logical name. For example,
                ``contact`` or ``account``.
            df: Polars DataFrame containing the rows to update.
            guid_col: Name of the DataFrame column containing the GUID for each
                Dataverse row.
            payload: Fixed mapping of Dataverse field names to values that will be
                applied to every row.
            payload_map: Mapping between values in ``payload_map_key`` and the
                Dataverse fields and values to update. Used when the payload varies
                between rows.
            payload_map_key: Name of the DataFrame column whose value is used to
                select an entry from ``payload_map``.
            batch_size: Maximum number of rows submitted in each request.
                Defaults to 500.

        Returns:
            ``None``. The number of updated rows is logged when processing
            completes.

        Raises:
            requests.HTTPError: If a batch fails after retrying an expired
                authentication token.
            requests.RequestException: If a network-level error occurs while
                communicating with Dataverse.
            KeyError: If ``guid_col`` is missing from the DataFrame, or if
                ``payload_map_key`` or a corresponding value is missing when using
                ``payload_map``.
            ValueError: If ``batch_size`` is less than 1, if both payload
                mechanisms are supplied, or if column mode is used and ``df``
                has no columns besides ``guid_col``.
        """
        if batch_size < 1:
            raise ValueError(
                "batch_size must be greater than 0. Use the update_row method instead."
            )

        if payload is not None and payload_map is not None:
            raise ValueError(
                "Provide at most one of 'payload' or 'payload_map'."
            )

        if guid_col not in df.columns:
            raise KeyError(f"guid_col '{guid_col}' not found in DataFrame.")

        if payload is None and payload_map is None:
            field_cols = [col for col in df.columns if col != guid_col]

            if not field_cols:
                raise ValueError(
                    "No fields to update. Supply 'payload', 'payload_map', "
                    "or DataFrame columns besides 'guid_col'."
                )

        if payload_map is not None and payload_map_key is None:
            raise ValueError(
                "'payload_map_key' is required when using 'payload_map'."
            )

        if not self.headers:
            self.authenticate()

        url = (
            f"{self.crm_url}/api/data/v9.2/"
            f"{set_name}/Microsoft.Dynamics.CRM.UpdateMultiple"
        )

        entity_name = f"Microsoft.Dynamics.CRM.{logical_name}"

        successful_count = 0

        rows = list(df.iter_rows(named=True))

        for i in range(0, len(rows), batch_size):
            batch = rows[i:i + batch_size]

            targets = []

            for row in batch:
                row_payload = {
                    "@odata.type": entity_name,
                    f"{logical_name}id": row[guid_col],
                }

                if payload is not None:
                    row_payload.update(payload)
                elif payload_map is not None:
                    row_payload.update(
                        payload_map[row[payload_map_key]]
                    )
                else:
                    row_payload.update(
                        {col: row[col] for col in field_cols}
                    )

                targets.append(row_payload)

            body = {"Targets": targets}

            log.debug(
                "Updating batch %s-%s in Dataverse table '%s'.",
                i,
                i + len(batch),
                set_name,
            )

            try:
                response = requests.post(
                    url,
                    headers=self.headers,
                    json=body,
                )

                if response.status_code == 401:
                    log.warning(
                        "Dataverse authentication expired while processing "
                        "batch %s-%s. Refreshing token and retrying.",
                        i,
                        i + len(batch),
                    )

                    self.authenticate()

                    response = requests.post(
                        url,
                        headers=self.headers,
                        json=body,
                    )

                response.raise_for_status()

            except HTTPError:
                log.error(
                    "UpdateMultiple failed for batch %s-%s "
                    "(HTTP %s): %s",
                    i,
                    i + len(batch),
                    response.status_code,
                    response.text,
                )

                raise

            except requests.RequestException:
                log.error(
                    "Network error while processing UpdateMultiple "
                    "batch %s-%s.",
                    i,
                    i + len(batch),
                )

                raise

            successful_count += len(batch)

        log.info(
            "UpdateMultiple complete. %s rows updated.",
            successful_count,
        )

    def add_row(
    self,
    table: str,
    payload: dict[str, object],
    ) -> str:
        
        """Create a new row in a Dataverse table.

        Args:
            table: Entity set name of the Dataverse table.
                For example, ``contacts`` or ``accounts``.
            payload: Dictionary containing the columns and values for
                the new row.

        Returns:
            The GUID of the newly created Dataverse row.

        Raises:
            requests.HTTPError: If the create request fails after retrying
                an expired authentication token.
        """
        if not self.headers:
            self.authenticate()

        url = f"{self.crm_url}/api/data/v9.2/{table}"

        log.debug(
            "Creating new row in Dataverse table '%s'.",
            table,
        )

        response = requests.post(
            url,
            headers=self.headers,
            json=payload,
        )

        if response.status_code == 401:
            log.warning(
                "Dataverse authentication expired while creating a row "
                "in table '%s'. Refreshing token and retrying.",
                table,
            )

            self.authenticate()

            response = requests.post(
                url,
                headers=self.headers,
                json=payload,
            )

        try:
            response.raise_for_status()
        except HTTPError:
            log.error(
                "Failed to create row in Dataverse table '%s' "
                "(HTTP %s): %s",
                table,
                response.status_code,
                response.text,
            )
            raise

            
        entity_id = response.headers.get("OData-EntityId")

        if not entity_id:
            raise RuntimeError(
                "Dataverse created the row but did not return an OData-EntityId."
            )

        row_id = entity_id.rstrip(")").split("(")[-1]

        log.debug(
            "Successfully created row '%s' in Dataverse table '%s'.",
            row_id,
            table,
        )

        return row_id

    def add_multiple(
        self,
        set_name: str,
        logical_name: str,
        df: pl.DataFrame,
        payload: dict[str, object] | None = None,
        batch_size: int = 500,
    ) -> list[str]:
        """Create multiple Dataverse rows using the CreateMultiple operation.

        Rows are submitted to Dataverse in batches. Each DataFrame column is
        treated as a Dataverse field, so column names must match the
        Dataverse logical (or ``@odata.bind``) field names.

        A fixed ``payload`` can optionally be supplied when the same Dataverse
        fields and values should be applied to every row. Values in
        ``payload`` take precedence over DataFrame columns of the same name.

        If Dataverse returns HTTP 401, the authentication token is refreshed and
        the failed request is retried once.

        Args:
            set_name: Dataverse entity set name used in the Web API endpoint.
                For example, ``contacts`` or ``accounts``.
            logical_name: Dataverse entity logical name. For example,
                ``contact`` or ``account``.
            df: Polars DataFrame containing the rows to create.
            payload: Fixed mapping of Dataverse field names to values that will be
                applied to every row.
            batch_size: Maximum number of rows submitted in each request.
                Defaults to 500.

        Returns:
            A list of GUIDs for the newly created Dataverse rows, in the same
            order as the rows in ``df``.

        Raises:
            requests.HTTPError: If a batch fails after retrying an expired
                authentication token.
            requests.RequestException: If a network-level error occurs while
                communicating with Dataverse.
            ValueError: If ``batch_size`` is less than 1.
        """
        if batch_size < 1:
            raise ValueError(
                "batch_size must be greater than 0. Use the add_row method instead."
            )

        if not self.headers:
            self.authenticate()

        url = (
            f"{self.crm_url}/api/data/v9.2/"
            f"{set_name}/Microsoft.Dynamics.CRM.CreateMultiple"
        )

        entity_name = f"Microsoft.Dynamics.CRM.{logical_name}"

        successful_count = 0
        created_ids = []

        rows = list(df.iter_rows(named=True))

        for i in range(0, len(rows), batch_size):
            batch = rows[i:i + batch_size]

            targets = []

            for row in batch:
                row_payload = {"@odata.type": entity_name}
                row_payload.update(row)

                if payload is not None:
                    row_payload.update(payload)

                targets.append(row_payload)

            body = {"Targets": targets}

            log.debug(
                "Creating batch %s-%s in Dataverse table '%s'.",
                i,
                i + len(batch),
                set_name,
            )

            try:
                response = requests.post(
                    url,
                    headers=self.headers,
                    json=body,
                )

                if response.status_code == 401:
                    log.warning(
                        "Dataverse authentication expired while processing "
                        "batch %s-%s. Refreshing token and retrying.",
                        i,
                        i + len(batch),
                    )

                    self.authenticate()

                    response = requests.post(
                        url,
                        headers=self.headers,
                        json=body,
                    )

                response.raise_for_status()

            except HTTPError:
                log.error(
                    "CreateMultiple failed for batch %s-%s "
                    "(HTTP %s): %s",
                    i,
                    i + len(batch),
                    response.status_code,
                    response.text,
                )

                raise

            except requests.RequestException:
                log.error(
                    "Network error while processing CreateMultiple "
                    "batch %s-%s.",
                    i,
                    i + len(batch),
                )

                raise

            created_ids.extend(response.json().get("Ids", []))
            successful_count += len(batch)

        log.info(
            "CreateMultiple complete. %s rows created.",
            successful_count,
        )

        return created_ids