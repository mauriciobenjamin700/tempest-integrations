"""Storage providers -- where uploaded files end up.

Available:

- **`google_drive`** -- a folder (or Shared Drive) in Google Drive, through a
  service account or a user's OAuth refresh token.

.. code-block:: python

    from tempest_integrations.storage.google_drive import GoogleDriveClient
"""

from tempest_integrations.storage import google_drive as google_drive

__all__: list[str] = ["google_drive"]
