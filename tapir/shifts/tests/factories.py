import datetime
import math

import factory

from tapir.accounts.tests.factories.factories import TapirUserFactory
from tapir.shifts.models import (
    WEEKDAY_CHOICES,
    Capability,
    CapabilityTranslation,
    Shift,
    ShiftSlot,
    ShiftSlotTemplate,
    ShiftTemplate,
    ShiftUserData,
    ShiftWatch,
    StaffingStatusChoices,
    UserCapability,
    UserCapabilityValidity,
)


class ShiftSlotTemplateFactory(factory.django.DjangoModelFactory[ShiftSlotTemplate]):
    class Meta:
        model = ShiftSlotTemplate

    name = factory.Faker("job")


class ShiftTemplateFactory(factory.django.DjangoModelFactory[ShiftTemplate]):
    class Meta:
        model = ShiftTemplate
        exclude = ("start_hour", "start_minute", "duration")
        skip_postgeneration_save = True

    name = factory.Faker("bs")
    weekday = factory.Iterator(WEEKDAY_CHOICES, getter=lambda day_choice: day_choice[0])

    start_hour = factory.Faker("pyint", max_value=19)
    start_minute = factory.Faker("pyint", max_value=59)
    duration = factory.Faker("pyint", min_value=1, max_value=4)
    start_time = factory.LazyAttribute(
        lambda shift_template: datetime.time(
            hour=shift_template.start_hour,
            minute=shift_template.start_minute,
        )
    )
    end_time = factory.LazyAttribute(
        lambda shift_template: datetime.time(
            hour=shift_template.start_hour + shift_template.duration,
            minute=shift_template.start_minute,
        )
    )

    @factory.post_generation
    def nb_slots(self, create, nb_slots, **kwargs):
        if not create:
            return
        if nb_slots is None:
            nb_slots = 1
        for _ in range(nb_slots):
            ShiftSlotTemplateFactory.create(shift_template=self)
        if not self.num_required_attendances:
            self.num_required_attendances = math.ceil(nb_slots / 2)
        self.save()


class ShiftSlotFactory(factory.django.DjangoModelFactory[ShiftSlot]):
    class Meta:
        model = ShiftSlot

    name = factory.Faker("job")


class ShiftFactory(factory.django.DjangoModelFactory[Shift]):
    class Meta:
        model = Shift
        exclude = ("start_hour", "start_minute", "duration", "nb_slots")
        skip_postgeneration_save = True

    name = factory.Faker("bs")

    duration = factory.Faker("pyint", min_value=1, max_value=4)
    start_time = factory.Faker("date_time", tzinfo=datetime.UTC)
    end_time = factory.LazyAttribute(
        lambda shift_template: shift_template.start_time
        + datetime.timedelta(hours=shift_template.duration)
    )

    @factory.post_generation
    def nb_slots(self, create, nb_slots, **kwargs):
        if not create:
            return
        if nb_slots is None:
            nb_slots = 1
        for _ in range(nb_slots):
            ShiftSlotFactory.create(shift=self)
        self.num_required_attendances = math.ceil(nb_slots / 2)
        self.save()


class ShiftWatchFactory(factory.django.DjangoModelFactory[ShiftWatch]):
    class Meta:
        model = ShiftWatch
        skip_postgeneration_save = True

    user = factory.SubFactory(TapirUserFactory)
    shift = factory.SubFactory(ShiftFactory)
    recurring_template = None

    last_staffing_status = StaffingStatusChoices.ALL_CLEAR

    last_valid_slot_ids = factory.LazyFunction(list)

    @factory.post_generation
    def staffing_status(self, create: bool, extracted, **kwargs):
        default = StaffingStatusChoices.UNDERSTAFFED
        values = extracted if extracted is not None else [default]
        if not create:
            self.staffing_status = values
            return
        self.staffing_status = values
        self.save()


class CapabilityTranslationFactory(
    factory.django.DjangoModelFactory[CapabilityTranslation]
):
    class Meta:
        model = CapabilityTranslation

    name = factory.Faker("sentence")
    description = factory.Faker("bs")
    language = "de"


class CapabilityFactory(factory.django.DjangoModelFactory[Capability]):
    can_expire = False
    default_validity = None

    class Meta:
        model = Capability
        skip_postgeneration_save = True

    class Params:
        expiring = factory.Trait(
            can_expire=True,
            default_validity=factory.Faker("pyint", min_value=1, max_value=36),
        )

    @factory.post_generation
    def translations(self: Capability, create, languages, **kwargs):
        if not create or not languages:
            return
        for language in languages:
            CapabilityTranslationFactory.create(capability=self, language=language)


class ShiftUserDataFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ShiftUserData
        django_get_or_create = ("user",)

    user = factory.SubFactory(TapirUserFactory)
    shift_partner = None
    is_frozen = False


class UserCapabilityFactory(factory.django.DjangoModelFactory[UserCapability]):
    class Meta:
        model = UserCapability

    shift_user_data = factory.SubFactory(ShiftUserDataFactory)
    capability = factory.SubFactory(CapabilityFactory)


class UserCapabilityValidityFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = UserCapabilityValidity

    shift_user_data = factory.SubFactory(ShiftUserDataFactory)
    capability = factory.SubFactory(CapabilityFactory)
    start_date = factory.Faker("date_object")
    end_date = factory.Faker("date_object")
