"""The publishing flow, shared by the real client and its fake.

Instagram publishes in steps: create a container with the media URL, wait for
Instagram to download and process it, publish the container. A carousel
repeats the first two for each item. :class:`InstagramPublisher` writes those
steps once, over five calls each implementation provides.
"""

from __future__ import annotations

import asyncio
import math
import time
from abc import ABC, abstractmethod
from collections.abc import Sequence

from tempest_integrations.social.instagram._errors import container_failure_error
from tempest_integrations.social.instagram.schemas import (
    InstagramCarouselItemSchema,
    InstagramContainerCreateSchema,
    InstagramContainerStatusEnum,
    InstagramContainerStatusSchema,
    InstagramMediaTypeEnum,
    InstagramPublishingLimitSchema,
    InstagramPublishResultSchema,
)

INSTAGRAM_PROCESSING_TIMEOUT: float = 300.0
"""Default wait for the media, in seconds: the five minutes Meta suggests."""

INSTAGRAM_POLL_INTERVAL: float = 5.0
"""Default pause after the first status check, in seconds. It doubles each time."""

INSTAGRAM_MAX_POLL_INTERVAL: float = 60.0
"""Longest pause between status checks, in seconds: the one Meta suggests."""


def _check_seconds(name: str, value: float) -> None:
    """Refuse a duration that is not a finite positive number.

    Args:
        name (str): Argument name used in the error.
        value (float): Candidate duration in seconds.

    Raises:
        ValueError: When it is zero, negative, infinite or NaN.
    """
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number")


class InstagramPublisher(ABC):
    """Publish photos, Reels, carousels and Stories.

    Type a service against this class: it takes
    :class:`~tempest_integrations.social.instagram.InstagramClient` in
    production and ``FakeInstagramClient`` in tests.
    """

    @abstractmethod
    async def create_media_container(
        self, ig_user_id: str, container: InstagramContainerCreateSchema
    ) -> str:
        """Create a media container. Nothing is published yet.

        Args:
            ig_user_id (str): Professional account id.
            container (InstagramContainerCreateSchema): What it holds.

        Returns:
            str: The container id, valid for 24 hours.
        """

    @abstractmethod
    async def get_container_status(
        self, container_id: str
    ) -> InstagramContainerStatusSchema:
        """Read the state of a container.

        Args:
            container_id (str): The container.

        Returns:
            InstagramContainerStatusSchema: Its state.
        """

    @abstractmethod
    async def publish_container(
        self, ig_user_id: str, creation_id: str
    ) -> InstagramPublishResultSchema:
        """Publish a container that is ready.

        When the answer is lost, the post may be online. The error carries
        ``container_id``: :meth:`get_container_status` answers ``PUBLISHED``
        if it went out.

        Args:
            ig_user_id (str): Professional account id.
            creation_id (str): The container.

        Returns:
            InstagramPublishResultSchema: The published media.
        """

    @abstractmethod
    async def get_media_permalink(self, media_id: str) -> str:
        """Read the public URL of a published media.

        Args:
            media_id (str): The published media.

        Returns:
            str: Its URL on Instagram.
        """

    @abstractmethod
    async def get_publishing_limit(
        self, ig_user_id: str
    ) -> InstagramPublishingLimitSchema:
        """Read how much of the 24-hour publishing limit was used.

        Args:
            ig_user_id (str): Professional account id.

        Returns:
            InstagramPublishingLimitSchema: Use and total.
        """

    async def _sleep(self, seconds: float) -> None:
        """Pause between two status checks.

        Args:
            seconds (float): How long.
        """
        await asyncio.sleep(seconds)

    def _clock(self) -> float:
        """Return the time the waiting is measured with.

        Returns:
            float: Monotonic seconds.
        """
        return time.monotonic()

    async def wait_for_container(
        self,
        container_id: str,
        *,
        timeout: float = INSTAGRAM_PROCESSING_TIMEOUT,
        poll_interval: float = INSTAGRAM_POLL_INTERVAL,
    ) -> InstagramContainerStatusSchema:
        """Wait until a container can be published.

        Checks at once, then after ``poll_interval``, doubling the pause up to
        :data:`INSTAGRAM_MAX_POLL_INTERVAL`.

        Args:
            container_id (str): The container.
            timeout (float): Longest wait in seconds.
            poll_interval (float): First pause in seconds.

        Returns:
            InstagramContainerStatusSchema: ``FINISHED`` or ``PUBLISHED``.

        Raises:
            ValueError: When ``timeout`` or ``poll_interval`` is not a finite
                positive number.
            InstagramMediaProcessingError: When processing failed, the
                container expired, or ``timeout`` passed. In the last case
                ``details["reason"]`` is ``"processing_timeout"`` and the
                container is still valid: call this method again later.
            InstagramApiError: When a status check fails.
        """
        _check_seconds("poll_interval", poll_interval)
        return await self._wait_until(
            container_id, self._deadline(timeout), poll_interval=poll_interval
        )

    def _deadline(self, timeout: float) -> float:
        """Return the moment a wait that starts now ends.

        Args:
            timeout (float): Longest wait in seconds.

        Returns:
            float: Reading of :meth:`_clock` at the end.

        Raises:
            ValueError: When ``timeout`` is not a finite positive number.
        """
        _check_seconds("timeout", timeout)
        return self._clock() + timeout

    async def _wait_until(
        self,
        container_id: str,
        deadline: float,
        *,
        poll_interval: float = INSTAGRAM_POLL_INTERVAL,
    ) -> InstagramContainerStatusSchema:
        """Wait for a container up to a moment shared with other waits.

        Args:
            container_id (str): The container.
            deadline (float): Reading of :meth:`_clock` to stop at. One that
                has passed still gets a status check.
            poll_interval (float): First pause in seconds.

        Returns:
            InstagramContainerStatusSchema: ``FINISHED`` or ``PUBLISHED``.

        Raises:
            InstagramMediaProcessingError: When processing failed, the
                container expired, or ``deadline`` passed.
        """
        pause: float = poll_interval
        while True:
            state = await self.get_container_status(container_id)
            if state.status_code in (
                InstagramContainerStatusEnum.FINISHED,
                InstagramContainerStatusEnum.PUBLISHED,
            ):
                return state
            if state.status_code != InstagramContainerStatusEnum.IN_PROGRESS:
                raise container_failure_error(
                    container_id,
                    expired=state.status_code == InstagramContainerStatusEnum.EXPIRED,
                    status=state.status,
                )
            remaining: float = deadline - self._clock()
            if remaining <= 0:
                from tempest_integrations.errors import InstagramMediaProcessingError

                raise InstagramMediaProcessingError.build(
                    reason="processing_timeout",
                    container_id=container_id,
                    message="Instagram was still processing when the wait ended",
                )
            await self._sleep(min(pause, remaining))
            pause = min(pause * 2, INSTAGRAM_MAX_POLL_INTERVAL)

    async def _publish(
        self,
        ig_user_id: str,
        container: InstagramContainerCreateSchema,
        *,
        deadline: float,
    ) -> InstagramPublishResultSchema:
        """Create a container, wait for it and publish it.

        Args:
            ig_user_id (str): Professional account id.
            container (InstagramContainerCreateSchema): What to publish.
            deadline (float): Reading of :meth:`_clock` to stop waiting at.

        Returns:
            InstagramPublishResultSchema: The published media.
        """
        container_id: str = await self.create_media_container(ig_user_id, container)
        await self._wait_until(container_id, deadline)
        return await self.publish_container(ig_user_id, container_id)

    async def publish_image_post(
        self,
        ig_user_id: str,
        image_url: str,
        *,
        caption: str | None = None,
        alt_text: str | None = None,
        timeout: float = INSTAGRAM_PROCESSING_TIMEOUT,
    ) -> InstagramPublishResultSchema:
        """Publish one photo.

        Args:
            ig_user_id (str): Professional account id.
            image_url (str): Public JPEG URL.
            caption (str | None): Text of the post.
            alt_text (str | None): Description of the photo.
            timeout (float): Longest wait for the media, in seconds.

        Returns:
            InstagramPublishResultSchema: The published media.

        Raises:
            ValueError: When an argument is refused before any request.
            InstagramMediaProcessingError: When the media is refused or slow.
            InstagramApiError: On any other failure.
        """
        return await self._publish(
            ig_user_id,
            InstagramContainerCreateSchema(
                image_url=image_url, caption=caption, alt_text=alt_text
            ),
            deadline=self._deadline(timeout),
        )

    async def publish_reel(
        self,
        ig_user_id: str,
        video_url: str,
        *,
        caption: str | None = None,
        cover_url: str | None = None,
        thumb_offset: int | None = None,
        share_to_feed: bool | None = None,
        timeout: float = INSTAGRAM_PROCESSING_TIMEOUT,
    ) -> InstagramPublishResultSchema:
        """Publish a video as a Reel.

        Args:
            ig_user_id (str): Professional account id.
            video_url (str): Public MP4 or MOV URL.
            caption (str | None): Text of the post.
            cover_url (str | None): Public JPEG URL of the cover. Wins over
                ``thumb_offset``.
            thumb_offset (int | None): Moment of the video to use as cover, in
                milliseconds.
            share_to_feed (bool | None): Whether it also appears in the feed.
                ``None`` leaves the choice to Instagram.
            timeout (float): Longest wait for the media, in seconds.

        Returns:
            InstagramPublishResultSchema: The published media.

        Raises:
            ValueError: When an argument is refused before any request.
            InstagramMediaProcessingError: When the media is refused or slow.
            InstagramApiError: On any other failure.
        """
        return await self._publish(
            ig_user_id,
            InstagramContainerCreateSchema(
                media_type=InstagramMediaTypeEnum.REELS,
                video_url=video_url,
                caption=caption,
                cover_url=cover_url,
                thumb_offset=thumb_offset,
                share_to_feed=share_to_feed,
            ),
            deadline=self._deadline(timeout),
        )

    async def publish_carousel(
        self,
        ig_user_id: str,
        items: Sequence[InstagramCarouselItemSchema],
        *,
        caption: str | None = None,
        timeout: float = INSTAGRAM_PROCESSING_TIMEOUT,
    ) -> InstagramPublishResultSchema:
        """Publish an album of photos and videos, in the order given.

        Args:
            ig_user_id (str): Professional account id.
            items (Sequence[InstagramCarouselItemSchema]): 2 to 20 items.
                Instagram crops every photo to the proportion of the first.
            caption (str | None): Text of the post.
            timeout (float): Longest wait for all the media together, in
                seconds.

        Returns:
            InstagramPublishResultSchema: The published media.

        Raises:
            ValueError: When an argument is refused before any request.
            InstagramMediaProcessingError: When a media is refused or slow.
            InstagramApiError: On any other failure.
        """
        InstagramContainerCreateSchema(
            media_type=InstagramMediaTypeEnum.CAROUSEL,
            children=[str(index) for index in range(len(items))],
            caption=caption,
        )
        deadline: float = self._deadline(timeout)
        children: list[str] = [
            await self.create_media_container(ig_user_id, item.to_container())
            for item in items
        ]
        for child in children:
            await self._wait_until(child, deadline)
        return await self._publish(
            ig_user_id,
            InstagramContainerCreateSchema(
                media_type=InstagramMediaTypeEnum.CAROUSEL,
                children=children,
                caption=caption,
            ),
            deadline=deadline,
        )

    async def publish_image_story(
        self,
        ig_user_id: str,
        image_url: str,
        *,
        timeout: float = INSTAGRAM_PROCESSING_TIMEOUT,
    ) -> InstagramPublishResultSchema:
        """Publish a photo as a Story.

        Args:
            ig_user_id (str): Professional account id.
            image_url (str): Public JPEG URL.
            timeout (float): Longest wait for the media, in seconds.

        Returns:
            InstagramPublishResultSchema: The published media.

        Raises:
            ValueError: When an argument is refused before any request.
            InstagramMediaProcessingError: When the media is refused or slow.
            InstagramApiError: On any other failure.
        """
        return await self._publish(
            ig_user_id,
            InstagramContainerCreateSchema(
                media_type=InstagramMediaTypeEnum.STORIES, image_url=image_url
            ),
            deadline=self._deadline(timeout),
        )

    async def publish_video_story(
        self,
        ig_user_id: str,
        video_url: str,
        *,
        timeout: float = INSTAGRAM_PROCESSING_TIMEOUT,
    ) -> InstagramPublishResultSchema:
        """Publish a video as a Story.

        Args:
            ig_user_id (str): Professional account id.
            video_url (str): Public MP4 or MOV URL.
            timeout (float): Longest wait for the media, in seconds.

        Returns:
            InstagramPublishResultSchema: The published media.

        Raises:
            ValueError: When an argument is refused before any request.
            InstagramMediaProcessingError: When the media is refused or slow.
            InstagramApiError: On any other failure.
        """
        return await self._publish(
            ig_user_id,
            InstagramContainerCreateSchema(
                media_type=InstagramMediaTypeEnum.STORIES, video_url=video_url
            ),
            deadline=self._deadline(timeout),
        )


__all__: list[str] = [
    "INSTAGRAM_MAX_POLL_INTERVAL",
    "INSTAGRAM_POLL_INTERVAL",
    "INSTAGRAM_PROCESSING_TIMEOUT",
    "InstagramPublisher",
]
