"""The ``tempest-geo`` names this package uses, or the extra that brings them.

Every module over :class:`~tempest_geo.PlaceSchema` imports it from here, so a
base install answers with the command to run instead of
``No module named 'tempest_geo'``.
"""

try:
    from tempest_geo.distance import haversine_km as haversine_km
    from tempest_geo.places import PlaceSchema as PlaceSchema
    from tempest_geo.schemas import Coordinate as Coordinate
except ImportError as error:
    raise ImportError(
        "The places clients require tempest-geo. "
        "Install with `pip install tempest-integrations[places]`."
    ) from error

__all__: list[str] = ["Coordinate", "PlaceSchema", "haversine_km"]
