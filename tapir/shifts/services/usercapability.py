import datetime
from datetime import timedelta
from typing import TYPE_CHECKING

from django.db.models import Max
from django.utils import timezone

from tapir.settings import EXPIRATION_SOON_WEEKS

if TYPE_CHECKING:
    from tapir.shifts.models import (
        UserCapability,
        UserCapabilityValidity,
    )


class UserCapabilityService:

    @classmethod
    def get_current_validity_period(
        cls, user_capability: UserCapability
    ) -> UserCapabilityValidity | None:
        today = timezone.localdate()
        return user_capability.validity_periods.active_temporal(today).first()

    @classmethod
    def expires_soon(
        cls,
        user_capability: UserCapability,
    ) -> bool:
        min_timedelta = timedelta(0)
        max_timedelta = timedelta(weeks=EXPIRATION_SOON_WEEKS)
        days_left = UserCapabilityService.time_until_expiration(user_capability)
        return days_left is not None and min_timedelta < days_left <= max_timedelta

    @classmethod
    def get_status(cls, user_capability: UserCapability):
        from tapir.shifts.models import CapabilityStatus

        if user_capability.pk is None:
            raise ValueError("UserCapability was deleted. Status not available")
        today = timezone.localdate()
        current = UserCapabilityService.get_current_validity_period(user_capability)
        if current is None and user_capability.capability.can_expire:
            future = user_capability.validity_periods.filter(
                start_date__gt=today
            ).first()
            if future is not None:
                return CapabilityStatus.NOT_STARTED
            return CapabilityStatus.EXPIRED

        if UserCapabilityService.expires_soon(user_capability=user_capability):
            return CapabilityStatus.EXPIRES_SOON

        return CapabilityStatus.ACTIVE

    @classmethod
    def time_until_expiration(cls, user_capability: UserCapability) -> timedelta | None:
        effective_end_date = UserCapabilityService.get_effective_end_date(
            user_capability
        )
        if effective_end_date is None:
            return None

        today = timezone.localdate()
        return effective_end_date - today

    # @classmethod
    # def get_effective_end_dates(cls):
    #     from tapir.shifts.models import (
    #         UserCapabilityValidity,
    #     )
    #
    #     today = timezone.localdate()
    #     next_end_date = UserCapabilityValidity.objects.filter(
    #         shift_user_data=OuterRef("shift_user_data"),
    #         capability=OuterRef("capability"),
    #         start_date=OuterRef("end_date") + timedelta(days=1),
    #     ).values("end_date")[:1]
    #
    #
    #     current_validities = (
    #         UserCapabilityValidity.objects.filter(
    #             start_date__lte=today,
    #             end_date__gte=today,
    #         ).annotate(
    #             actual_end_date=Coalesce(
    #                 Subquery(next_end_date),
    #                 "end_date",
    #             )
    #         )
    #     )
    #
    #     return current_validities

    @classmethod
    def get_effective_end_date(
        cls, user_capability: UserCapability
    ) -> datetime.date | None:
        """
        Returns the effective end date of this User-capability.

        If one or more later validity periods exist (with or without a gap in between),
        the end date of the next validity period is returned. Otherwise the
        end date of the current validity period is returned.
        Returns None if there is no current validity period or it has no end date.
        """
        current = UserCapabilityService.get_current_validity_period(user_capability)
        if current is None:
            return None

        next_validities = user_capability.validity_periods.filter(
            start_date__gt=current.start_date
        )

        max_later_end = next_validities.aggregate(max_end=Max("end_date"))["max_end"]
        if max_later_end is None:
            return current.end_date

        return max(current.end_date, max_later_end)
