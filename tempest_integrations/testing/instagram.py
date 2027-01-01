"""Stand-in for the Instagram publishing client.

:class:`FakeInstagramClient` keeps containers and posts in memory. The
publishing flow itself is the real one, inherited from
:class:`~tempest_integrations.social.instagram.InstagramPublisher`, so a test
goes through the same steps and the same validation, without waiting.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from tempest_integrations.social.instagram.publisher import InstagramPublisher
from tempest_integrations.social.instagram.schemas import (
    InstagramContainerCreateSchema,
    InstagramContainerStatusEnum,
    InstagramContainerStatusSchema,
    InstagramPublishingLimitSchema,
    InstagramPublishResultSchema,
    validate_instagram_id,
)
from tempest_integrations.testing._control import _Steerable


@dataclass(frozen=True, slots=True)
class PublishedInstagramMedia:
    """One post recorded by :class:`FakeInstagramClient`.

    Attributes:
        media_id (str): Id assigned by the fake.
        ig_user_id (str): Account it was published to.
        container (InstagramContainerCreateSchema): What was published.
        items (tuple[InstagramContainerCreateSchema, ...]): Items of a
            carousel, in order. Empty for the other types.
    """

    media_id: str
    ig_user_id: str
    container: InstagramContainerCreateSchema
    items: tuple[InstagramContainerCreateSchema, ...] = ()


class FakeInstagramClient(_Steerable, InstagramPublisher):
    """In-memory stand-in for ``InstagramClient``.

    Example:
        >>> fake = FakeInstagramClient(polls_until_ready=2)
        >>> post = await fake.publish_reel(
        ...     "17841400000000000", "https://cdn.example.com/reel.mp4"
        ... )
        >>> fake.published[0].media_id == post.media_id
        True

    Attributes:
        calls (list[str]): Names of the methods that ran, in order.
        containers (dict[str, InstagramContainerCreateSchema]): Containers
            created, by id.
        published (list[PublishedInstagramMedia]): Posts, in order.
        waited_seconds (float): Time the real client would have slept.
    """

    def __init__(
        self, *, polls_until_ready: int = 0, quota_total: int | None = 50
    ) -> None:
        """Start with nothing created.

        Args:
            polls_until_ready (int): How many status checks of each container
                answer ``IN_PROGRESS`` before the final state.
            quota_total (int | None): Total :meth:`get_publishing_limit`
                reports. It is not enforced.
        """
        super().__init__()
        self._sequence: int = 17000000000000000
        self._polls_until_ready: int = polls_until_ready
        self._quota_total: int | None = quota_total
        self._pending: dict[str, int] = {}
        self._states: dict[str, InstagramContainerStatusSchema] = {}
        self._outcomes: deque[InstagramContainerStatusSchema] = deque()
        self.containers: dict[str, InstagramContainerCreateSchema] = {}
        self.published: list[PublishedInstagramMedia] = []
        self.waited_seconds: float = 0.0

    async def __aenter__(self) -> FakeInstagramClient:
        """Enter async context and return ``self``.

        Returns:
            FakeInstagramClient: This fake client instance.
        """
        return self

    async def __aexit__(self, *_: object) -> None:
        """Close the fake client on context exit."""
        await self.aclose()

    async def aclose(self) -> None:
        """No-op close matching :meth:`InstagramClient.aclose`."""
        self._record("aclose")

    async def _sleep(self, seconds: float) -> None:
        """Move the fake clock instead of sleeping.

        Args:
            seconds (float): How long the real client would sleep.
        """
        self.waited_seconds += seconds

    def _clock(self) -> float:
        """Return the fake clock.

        Returns:
            float: Seconds slept so far.
        """
        return self.waited_seconds

    def _next_id(self) -> str:
        """Return a new numeric id.

        Returns:
            str: The id.
        """
        self._sequence += 1
        return str(self._sequence)

    def fail_processing_next(
        self, subcode: int = 2207026, *, expired: bool = False
    ) -> None:
        """Make the next container created fail instead of finishing.

        Args:
            subcode (int): Meta's error subcode. The default is an
                unsupported video format.
            expired (bool): End in ``EXPIRED`` instead of ``ERROR``.
        """
        self._outcomes.append(
            InstagramContainerStatusSchema(
                status_code=InstagramContainerStatusEnum.EXPIRED, status="Expired"
            )
            if expired
            else InstagramContainerStatusSchema(
                status_code=InstagramContainerStatusEnum.ERROR,
                status=f"Error: Media upload has failed with error code {subcode}",
            )
        )

    async def create_media_container(
        self, ig_user_id: str, container: InstagramContainerCreateSchema
    ) -> str:
        """Record a container.

        Args:
            ig_user_id (str): Professional account id.
            container (InstagramContainerCreateSchema): What it holds.

        Returns:
            str: The container id.

        Raises:
            ValueError: When ``ig_user_id`` is malformed.
            BaseException: Whatever :meth:`fail_next` queued.
        """
        self._record("create_media_container")
        validate_instagram_id(ig_user_id, field="ig_user_id")
        container_id: str = self._next_id()
        self.containers[container_id] = container
        self._pending[container_id] = self._polls_until_ready
        self._states[container_id] = (
            self._outcomes.popleft()
            if self._outcomes
            else InstagramContainerStatusSchema(
                status_code=InstagramContainerStatusEnum.FINISHED
            )
        )
        return container_id

    async def get_container_status(
        self, container_id: str
    ) -> InstagramContainerStatusSchema:
        """Answer the state of a container.

        Args:
            container_id (str): The container.

        Returns:
            InstagramContainerStatusSchema: ``IN_PROGRESS`` for the first
            ``polls_until_ready`` checks, then the final state.

        Raises:
            ValueError: When ``container_id`` is malformed.
            KeyError: When the container was not created here.
            BaseException: Whatever :meth:`fail_next` queued.
        """
        self._record("get_container_status")
        container: str = validate_instagram_id(container_id, field="container id")
        if self._pending[container] > 0:
            self._pending[container] -= 1
            return InstagramContainerStatusSchema(
                status_code=InstagramContainerStatusEnum.IN_PROGRESS
            )
        return self._states[container]

    async def publish_container(
        self, ig_user_id: str, creation_id: str
    ) -> InstagramPublishResultSchema:
        """Record a post.

        Args:
            ig_user_id (str): Professional account id.
            creation_id (str): The container.

        Returns:
            InstagramPublishResultSchema: The published media.

        Raises:
            ValueError: When an id is malformed.
            KeyError: When the container was not created here.
            InstagramMediaProcessingError: When the container is not ready, as
                the real API answers.
            BaseException: Whatever :meth:`fail_next` queued.
        """
        self._record("publish_container")
        account: str = validate_instagram_id(ig_user_id, field="ig_user_id")
        container_id: str = validate_instagram_id(creation_id, field="container id")
        container: InstagramContainerCreateSchema = self.containers[container_id]
        ready: bool = (
            self._pending[container_id] == 0
            and self._states[container_id].status_code
            == InstagramContainerStatusEnum.FINISHED
        )
        if not ready:
            from tempest_integrations.errors import InstagramMediaProcessingError

            raise InstagramMediaProcessingError.build(
                upstream_status=400,
                reason="container_not_ready",
                error_code=9007,
                error_subcode=2207027,
                container_id=container_id,
            )
        media_id: str = self._next_id()
        self._states[container_id] = InstagramContainerStatusSchema(
            status_code=InstagramContainerStatusEnum.PUBLISHED
        )
        self.published.append(
            PublishedInstagramMedia(
                media_id=media_id,
                ig_user_id=account,
                container=container,
                items=tuple(self.containers[child] for child in container.children),
            )
        )
        return InstagramPublishResultSchema(
            media_id=media_id, container_id=container_id
        )

    async def get_media_permalink(self, media_id: str) -> str:
        """Answer a URL made from the id.

        Args:
            media_id (str): The published media.

        Returns:
            str: ``https://www.instagram.com/p/fake-<media_id>/``.

        Raises:
            ValueError: When ``media_id`` is malformed.
            BaseException: Whatever :meth:`fail_next` queued.
        """
        self._record("get_media_permalink")
        media: str = validate_instagram_id(media_id, field="media id")
        return f"https://www.instagram.com/p/fake-{media}/"

    async def get_publishing_limit(
        self, ig_user_id: str
    ) -> InstagramPublishingLimitSchema:
        """Answer how many posts the account has here.

        Args:
            ig_user_id (str): Professional account id.

        Returns:
            InstagramPublishingLimitSchema: Use and total.

        Raises:
            ValueError: When ``ig_user_id`` is malformed.
            BaseException: Whatever :meth:`fail_next` queued.
        """
        self._record("get_publishing_limit")
        account: str = validate_instagram_id(ig_user_id, field="ig_user_id")
        return InstagramPublishingLimitSchema(
            quota_usage=sum(post.ig_user_id == account for post in self.published),
            quota_total=self._quota_total,
            quota_duration=86400,
        )


__all__: list[str] = ["FakeInstagramClient", "PublishedInstagramMedia"]
