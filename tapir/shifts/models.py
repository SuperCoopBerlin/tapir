from __future__ import annotations

import calendar
import datetime
from datetime import timedelta
from functools import cmp_to_key

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import (
    Case,
    CharField,
    DateField,
    Exists,
    ExpressionWrapper,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.db.models.signals import pre_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _

from tapir.accounts.models import TapirUser
from tapir.log.models import LogEntry, ModelLogEntry, UpdateModelLogEntry
from tapir.settings import EXPIRATION_SOON_WEEKS
from tapir.utils.models import (
    PREFERRED_LANGUAGES,
    DurationModelMixin,
    DurationModelMixinQuerySet,
)
from tapir.utils.shortcuts import (
    compare_languages_english_goes_first,
    get_html_link,
    get_monday,
    get_timezone_aware_datetime,
)
from tapir.utils.user_utils import UserUtils


class ShiftSlotWarning:
    IN_THE_MORNING_EVERYONE_HELPS_STORAGE = "in_the_morning_everyone_helps_storage"
    IN_THE_EVENING_EVERYONE_HELPS_CLEAN = "in_the_evening_everyone_helps_clean"
    BREAD_PICKUP_NEEDS_A_VEHICLE = "bread_picked_needs_a_vehicle"
    MUST_BE_ABLE_TO_CARRY_HEAVY_WEIGHTS = "must_be_able_to_carry_heavy_weights"
    MUST_NOT_BE_SCARED_OF_HEIGHTS = "must_not_be_scared_of_heights"


SHIFT_SLOT_WARNING_CHOICES = {
    ShiftSlotWarning.IN_THE_MORNING_EVERYONE_HELPS_STORAGE: _(
        "I understand that all working groups help the Warenannahme & Lager working group until the shop opens."
    ),
    ShiftSlotWarning.IN_THE_EVENING_EVERYONE_HELPS_CLEAN: _(
        "I understand that all working groups help the Reinigung & Aufräumen working group after the shop closes."
    ),
    ShiftSlotWarning.BREAD_PICKUP_NEEDS_A_VEHICLE: _(
        "I understand that I need my own vehicle in order to pick up the bread. A cargo bike can be borrowed, more infos in Slack in the #cargobike channel"
    ),
    ShiftSlotWarning.MUST_BE_ABLE_TO_CARRY_HEAVY_WEIGHTS: _(
        "I understand that I may need to carry heavy weights for this shift."
    ),
    ShiftSlotWarning.MUST_NOT_BE_SCARED_OF_HEIGHTS: _(
        "I understand that I may need to work high, for example up a ladder. I do not suffer from fear of heights."
    ),
}


class ShiftNames:
    NAME_INT_PAIRS = [
        {"name": "A", "index": 0},
        {"name": "B", "index": 1},
        {"name": "C", "index": 2},
        {"name": "D", "index": 3},
    ]

    @staticmethod
    def get_name(index: int) -> str | None:
        for pair in ShiftNames.NAME_INT_PAIRS:
            if pair["index"] == index:
                return pair["name"]
        return None

    @staticmethod
    def get_index(name: str) -> int | None:
        for pair in ShiftNames.NAME_INT_PAIRS:
            if pair["name"] == name:
                return pair["index"]
        return None


class ShiftTemplateGroup(models.Model):
    """ShiftTemplateGroup represents a collection of ShiftTemplates that are usually instantiated together.

    Normally, this will be a week of shifts in the ABCD system, so one ShiftTemplateGroup might be "Week A".
    """

    name = models.CharField(blank=False, max_length=255)
    NAME_INT_PAIRS = [
        {"name": "A", "index": 0},
        {"name": "B", "index": 1},
        {"name": "C", "index": 2},
        {"name": "D", "index": 3},
    ]

    def __str__(self):
        return f"{self.__class__.__name__}: {self.name} (#{self.id})"

    def get_group_index(self) -> int | None:
        for pair in ShiftTemplateGroup.NAME_INT_PAIRS:
            if pair["name"] == self.name:
                return pair["index"]
        return None

    @staticmethod
    def get_group_from_index(index: int) -> ShiftTemplateGroup | None:
        for pair in ShiftTemplateGroup.NAME_INT_PAIRS:
            if pair["index"] == index:
                return ShiftTemplateGroup.objects.get(name=pair["name"])
        return None


# Generate weekdays, 0 is Monday, 6 is Sunday
WEEKDAY_CHOICES = [
    (i, _(calendar.day_name[i])) for i in calendar.Calendar().iterweekdays()
]


class ShiftTemplate(models.Model):
    """ShiftTemplate represents a (usually recurring) shift that may be instantiated as a concrete Shift.

    Usually, a ShiftTemplate will be part of a ShiftTemplateGroup, such as "Week A". ShiftTemlates has an associated
    weekday. So "Week A" may have a ShiftTemplate for Tuesday 9:00 - 12:00. When instantiating the ShiftTemplateGroup,
    a Shift will be created on Tuesday of the selected week.

    ShiftTemplates also have ShiftAttendanceTemplates associated with them that represent regularly-occurring shift
    placements of workers. For example, John might work every shift in Week A on Tue 9:00 - 12:00. Every time a Shift
    is instantiated from the ShiftTemplate, a ShiftAttendance is automatically created to track John's attendance.

    When ShiftAttendanceTemplates change, ShiftAttendances of already-generated future shifts are automatically updated
    with the members that have joined or left the ShiftTemplate. This is because Shifts are usually generated for a year
    in advance but memberships in the work squads change throughout the year."""

    name = models.CharField(blank=False, max_length=255)
    description = models.TextField(blank=True, null=False, default="")
    group = models.ForeignKey(
        ShiftTemplateGroup,
        related_name="shift_templates",
        null=True,
        on_delete=models.PROTECT,
    )
    num_required_attendances = models.PositiveIntegerField(
        default=0,
        help_text=_(
            "If there are less members registered to a shift than that number, "
            "it will be highlighted in the shift calendar. The number of required attendances can't be higher than the slots in the resp. shift."
        ),
    )
    weekday = models.IntegerField(blank=True, null=True, choices=WEEKDAY_CHOICES)
    start_time = models.TimeField(blank=False)
    end_time = models.TimeField(blank=False)
    start_date = models.DateField(
        blank=True,
        null=True,
        help_text=_(
            "This determines from which date shifts should be generated from this ABCD shift."
        ),
    )
    end_date = models.DateField(
        blank=True,
        null=True,
        help_text=_("All shifts after this date will be cancelled."),
    )
    flexible_time = models.BooleanField(
        verbose_name=_("Flexible time"),
        help_text=_(
            "If enabled, members who register for that shift can choose themselves the time where they come do their shift."
        ),
        default=False,
        blank=False,
        null=False,
    )

    def __str__(self):
        display_name = "{}: {} {} {}-{}".format(
            self.__class__.__name__,
            self.name,
            self.get_weekday_display(),
            self.start_time.strftime("%H:%M"),
            self.end_time.strftime("%H:%M"),
        )
        if self.group:
            display_name = f"{display_name} ({self.group.name})"
        return f"{display_name} (#{self.id})"

    def get_absolute_url(self):
        return reverse("shifts:shift_template_detail", args=[self.pk])

    def get_attendance_templates(self):
        return ShiftAttendanceTemplate.objects.filter(
            slot_template__in=self.slot_templates.all()
        )

    def get_future_generated_shifts(self, now=None):
        return self.generated_shifts.filter(
            start_time__gt=now or timezone.now()
        ).order_by("start_time")

    def get_past_generated_shifts(self, now=None):
        return self.generated_shifts.filter(
            start_time__lte=now or timezone.now()
        ).order_by("-start_time")

    def get_display_name(self):
        display_name = "{} {} {} - {}".format(
            self.name,
            _(self.get_weekday_display()),
            self.start_time.strftime("%H:%M"),
            self.end_time.strftime("%H:%M"),
        )
        if self.group:
            display_name = f"{display_name} ({self.group.name})"
        return display_name

    def _build_shift(self, start_date: datetime.date):
        shift_date = start_date
        # If this is a shift that is not part of a group and just gets placed manually, just use the day selected
        if self.weekday:
            while True:
                if shift_date.weekday() == self.weekday:
                    break
                shift_date += datetime.timedelta(days=1)

        start_time = get_timezone_aware_datetime(shift_date, self.start_time)
        end_time = get_timezone_aware_datetime(shift_date, self.end_time)

        return Shift(
            shift_template=self,
            name=self.name,
            start_time=start_time,
            end_time=end_time,
            description=self.description,
            num_required_attendances=self.num_required_attendances,
            flexible_time=self.flexible_time,
        )

    @transaction.atomic
    def create_shift_if_necessary(self, start_date: datetime.date) -> Shift:
        generated_shift = self._build_shift(start_date=start_date)

        existing_shift = self.generated_shifts.filter(
            start_time__date=generated_shift.start_time.date()
        ).first()
        if existing_shift:
            return existing_shift

        generated_shift.save()
        for slot_template in self.slot_templates.all().select_related(
            "attendance_template"
        ):
            slot = slot_template.create_slot_from_template(generated_shift)
            slot.update_attendance_from_template()

        return generated_shift

    def update_future_shift_attendances(self, now=None):
        for slot_template in self.slot_templates.all():
            slot_template.update_future_slot_attendances(now)

    def add_slot_template_and_update_future_shifts(
        self, slot_name: str, required_capabilities: list
    ):
        slot_template = ShiftSlotTemplate.objects.create(
            name=slot_name,
            shift_template=self,
            required_capabilities=required_capabilities,
        )
        for shift in self.generated_shifts.filter(start_time__gt=timezone.now()):
            slot_template.create_slot_from_template(shift)

    def update_future_generated_shifts_to_fit_this(self):
        with transaction.atomic():
            for shift in self.get_future_generated_shifts():
                shift.update_to_fit_template()

    def clean(self):
        if self.start_time >= self.end_time:
            raise ValidationError(
                f"The shift must end after it starts. Given start time: {self.start_time}. Given end time: {self.end_time}"
            )


class Capability(models.Model):
    can_expire = models.BooleanField(
        _("Can Expire"),
        default=False,
        help_text=_("Whether this capability can expire."),
    )
    default_validity = models.PositiveIntegerField(
        _("Default Validity Period (months)"),
        null=True,
        blank=True,
        help_text=_(
            "Default validity period in months if no explicit end date is set."
        ),
    )
    show_only_when_not_active = models.BooleanField(
        default=False,
        help_text=_(
            "Whether the qualification is hidden by default and only shown when expires soon or expired"
        ),
    )

    def get_current_translation(self) -> CapabilityTranslation | None:
        current_language = get_language()
        translations = list(self.capabilitytranslation_set.all())

        if len(translations) == 0:
            return None

        for translation in translations:
            if translation.language == current_language or not current_language:
                return translation

        translations.sort(key=cmp_to_key(compare_languages_english_goes_first))
        return translations[0]

    def clean(self):
        if self.can_expire and not self.default_validity:
            raise ValidationError(
                _("Default validity period is required for expiring capabilities.")
            )


class CapabilityTranslation(models.Model):
    language = models.CharField(
        _("Language"),
        choices=PREFERRED_LANGUAGES,
        default="de",
        max_length=16,
    )
    name = models.CharField(_("Name"), max_length=255)
    description = models.TextField(_("Description"))
    capability = models.ForeignKey(Capability, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["capability", "language"],
                name="unique_capability_translation_per_language",
            )
        ]


class RequiredCapabilitiesMixin:
    # Théo 23.12.22 the required_capabilities field could be moved to this class, but we'd need to migrate
    # the data from ShiftSlot and ShiftSlotTemplate to it first
    def get_required_capabilities_display(self: ShiftSlotTemplate | ShiftSlot):
        return ", ".join(
            [
                capability.get_current_translation().name
                for capability in self.required_capabilities.all().prefetch_related(
                    "capabilitytranslation_set"
                )
            ]
        )

    def get_required_capabilities_dict(self: ShiftSlotTemplate | ShiftSlot):
        """
        returns required capabilities as dictionary with corresponding translation
        """
        return {
            capability: capability.get_current_translation().name
            for capability in self.required_capabilities.all().prefetch_related(
                "capabilitytranslation_set"
            )
        }


class ShiftSlotTemplate(RequiredCapabilitiesMixin, models.Model):
    name = models.CharField(blank=True, max_length=255)
    shift_template = models.ForeignKey(
        ShiftTemplate,
        related_name="slot_templates",
        null=False,
        blank=False,
        on_delete=models.CASCADE,
    )

    required_capabilities = models.ManyToManyField(Capability)

    warnings = ArrayField(
        models.CharField(
            max_length=128, choices=SHIFT_SLOT_WARNING_CHOICES.items(), blank=False
        ),
        default=list,
        blank=True,
        null=False,
    )

    def __str__(self):
        return f"{self.name}, {self.shift_template} (#{self.id})"

    def get_display_name(self):
        display_name = self.shift_template.get_display_name()
        if self.name:
            display_name = f"{self.name} {display_name}"
        return display_name

    def user_can_attend(self, user):
        return (
            # Slot must not be attended yet
            not hasattr(self, "attendance_template")
            and
            # User isn't already registered for this shift
            not self.shift_template.get_attendance_templates()
            .filter(user=user)
            .exists()
            and
            # User must have all required capabilities
            set(self.required_capabilities.all()).issubset(
                user.shift_user_data.capabilities.all()
            )
        )

    def get_attendance_template(self):
        return (
            self.attendance_template if hasattr(self, "attendance_template") else None
        )

    def update_future_slot_attendances(self, now=None):
        slots = (
            self.generated_slots.filter(shift__start_time__gt=now or timezone.now())
            .select_related("shift")
            .prefetch_related(
                "slot_template__attendance_template__user__shift_user_data__shift_exemptions"
            )
        )
        for slot in slots:
            slot.update_attendance_from_template()

    def create_slot_from_template(self, shift: Shift):
        slot = ShiftSlot.objects.create(
            slot_template=self,
            name=self.name,
            shift=shift,
            warnings=self.warnings,
        )
        slot.required_capabilities.set(self.required_capabilities.all())
        return slot


class ShiftAttendanceTemplate(models.Model):
    user = models.ForeignKey(
        TapirUser, related_name="shift_attendance_templates", on_delete=models.CASCADE
    )
    slot_template = models.OneToOneField(
        ShiftSlotTemplate, related_name="attendance_template", on_delete=models.CASCADE
    )
    custom_time = models.TimeField(
        blank=False,
        null=True,
        verbose_name=_("Chosen time"),
        help_text=_(
            "This shift lets you choose at what time you come during the day of the shift. "
            "In order to help organising the attendance, please specify when you expect to come."
            "Setting or updating this field will set the time for all individual shifts generated from this ABCD shift."
            "You can update the time of a single shift individually and at any time on the shift page."
        ),
    )

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.slot_template.update_future_slot_attendances()

    def cancel_attendances(self, starting_from: datetime.datetime):
        for attendance in ShiftAttendance.objects.filter(
            slot__in=self.slot_template.generated_slots.all(),
            user=self.user,
            slot__shift__start_time__gte=starting_from,
        ):
            attendance.state = ShiftAttendance.State.CANCELLED
            attendance.save()


class ShiftAttendanceTemplateLogEntry(ModelLogEntry):
    class Meta:
        abstract = True

    slot_template_name = models.CharField(blank=True, max_length=255)
    # The slot may be null for entries created before september 2024
    # (we used to save only the shift template, not the slot template)
    # The slot can also be null if the shift still exists but the slot is deleted.
    slot_template = models.ForeignKey(
        ShiftSlotTemplate, null=True, on_delete=models.SET_NULL
    )
    shift_template = models.ForeignKey(ShiftTemplate, on_delete=models.CASCADE)

    def populate(
        self,
        actor: TapirUser | User,
        tapir_user: TapirUser,
        shift_attendance_template: ShiftAttendanceTemplate,
    ):
        self.slot_template_name = shift_attendance_template.slot_template.name
        self.slot_template = shift_attendance_template.slot_template
        self.shift_template = shift_attendance_template.slot_template.shift_template
        return super().populate_base(
            actor=actor, tapir_user=tapir_user, model=shift_attendance_template
        )


class CreateShiftAttendanceTemplateLogEntry(ShiftAttendanceTemplateLogEntry):
    template_name = "shifts/log/create_shift_attendance_template_log_entry.html"


class DeleteShiftAttendanceTemplateLogEntry(ShiftAttendanceTemplateLogEntry):
    template_name = "shifts/log/delete_shift_attendance_template_log_entry.html"

    comment = models.CharField(null=True, max_length=255)

    def populate(
        self,
        actor: TapirUser | User | None,
        tapir_user: TapirUser,
        shift_attendance_template: ShiftAttendanceTemplate,
        comment: str,
    ):
        self.comment = comment
        return super().populate(
            actor=actor,
            tapir_user=tapir_user,
            shift_attendance_template=shift_attendance_template,
        )


class Shift(models.Model):
    # ShiftTemplate that this shift was generated from, may be null for manually-created shifts
    shift_template = models.ForeignKey(
        ShiftTemplate,
        null=True,
        blank=True,
        related_name="generated_shifts",
        on_delete=models.SET_NULL,
    )

    name = models.CharField(blank=False, max_length=255)
    num_required_attendances = models.PositiveIntegerField(
        verbose_name=_("Number of required attendances"),
        help_text=_(
            "If there are less members registered to a shift than that number, "
            "it will be highlighted in the shift calendar. The number of required attendances can't be higher than the slots in the resp. shift."
        ),
        default=0,
    )
    description = models.TextField(
        verbose_name=_("Description"),
        help_text=_("Is shown on the shift page below the title"),
        blank=True,
        null=False,
        default="",
    )

    flexible_time = models.BooleanField(
        verbose_name=_("Flexible time"),
        help_text=_(
            "If enabled, members who register for that shift can choose themselves the time where they come do their shift."
        ),
        default=False,
        blank=False,
        null=False,
    )

    start_time = models.DateTimeField(
        blank=False,
        help_text=_(
            "If 'flexible time' is enabled, then the time component is ignored"
        ),
    )
    end_time = models.DateTimeField(
        blank=False,
        help_text=_(
            "If 'flexible time' is enabled, then the time component is ignored"
        ),
    )
    deleted = models.BooleanField(default=False)
    cancelled = models.BooleanField(default=False)
    cancelled_reason = models.CharField(
        null=True, max_length=1000, verbose_name=_("Cancellation reason")
    )

    NB_DAYS_FOR_SELF_UNREGISTER = 7
    NB_DAYS_FOR_SELF_LOOK_FOR_STAND_IN = 2

    def __str__(self):
        display_name = "{}: {} {}-{}".format(
            self.__class__.__name__,
            self.name,
            timezone.localtime(self.start_time).strftime("%a %Y-%m-%d %H:%M"),
            timezone.localtime(self.end_time).strftime("%H:%M"),
        )
        if self.shift_template and self.shift_template.group:
            display_name = f"{display_name} ({self.shift_template.group.name})"

        display_name = f"{display_name} [{self.get_valid_attendances().count()}/{self.slots.count()}]"

        return f"{display_name} (#{self.id})"

    def get_display_name(self):
        display_name = "{} {} - {}".format(
            self.name,
            timezone.localtime(self.start_time).strftime("%a, %d %b %Y %H:%M"),
            timezone.localtime(self.end_time).strftime("%H:%M"),
        )
        if self.shift_template and self.shift_template.group:
            display_name = f"{display_name} ({self.shift_template.group.name})"

        return display_name

    def get_absolute_url(self):
        return reverse("shifts:shift_detail", args=[self.pk])

    def get_display_url(self):
        display_name = self.get_display_name()
        if self.cancelled:
            display_name = format_html(
                '<span aria-label="This shift is cancelled" title="This shift is cancelled"><del>{}</del></span>',
                display_name,
            )
        return get_html_link(
            f"{settings.SITE_URL}{self.get_absolute_url()}", display_name
        )

    def get_attendances(self) -> ShiftAttendance.ShiftAttendanceQuerySet:
        return ShiftAttendance.objects.filter(slot__shift=self)

    def get_valid_attendances(self) -> ShiftAttendance.ShiftAttendanceQuerySet:
        return self.get_attendances().with_valid_state()

    def is_in_the_future(self) -> bool:
        return self.start_time > timezone.now()

    def update_to_fit_template(self):
        date = get_monday(self.start_time.date()) + datetime.timedelta(
            days=self.shift_template.weekday
        )
        self.start_time = get_timezone_aware_datetime(
            date, self.shift_template.start_time
        )
        self.end_time = get_timezone_aware_datetime(date, self.shift_template.end_time)
        self.name = self.shift_template.name
        self.description = self.shift_template.description
        self.num_required_attendances = self.shift_template.num_required_attendances
        self.save()


class ShiftAttendanceLogEntry(ModelLogEntry):
    class Meta:
        abstract = True

    exclude_fields = ["slot"]

    slot_name = models.CharField(blank=True, max_length=255)
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE)
    state = models.IntegerField(null=True)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.state is not None:
            context["state_name"] = SHIFT_ATTENDANCE_STATES[self.state]
        return context

    def populate(
        self,
        actor: TapirUser | User,
        tapir_user: TapirUser,
        attendance: ShiftAttendance,
    ):
        self.slot_name = attendance.slot.name
        self.shift = attendance.slot.shift
        self.state = attendance.state
        return super().populate_base(
            actor=actor, tapir_user=tapir_user, model=attendance
        )


class CreateShiftAttendanceLogEntry(ShiftAttendanceLogEntry):
    template_name = "shifts/log/create_shift_attendance_log_entry.html"


class ShiftAttendanceTakenOverLogEntry(ShiftAttendanceLogEntry):
    template_name = "shifts/log/shift_attendance_taken_over_log_entry.html"


class ShiftSlot(RequiredCapabilitiesMixin, models.Model):
    slot_template = models.ForeignKey(
        ShiftSlotTemplate,
        null=True,
        blank=True,
        related_name="generated_slots",
        on_delete=models.SET_NULL,
    )

    name = models.CharField(blank=True, max_length=255)
    shift = models.ForeignKey(
        Shift, related_name="slots", null=False, blank=False, on_delete=models.CASCADE
    )

    required_capabilities = models.ManyToManyField(Capability)

    warnings = ArrayField(
        models.CharField(
            max_length=128, choices=SHIFT_SLOT_WARNING_CHOICES.items(), blank=False
        ),
        default=list,
        blank=True,
        null=False,
    )

    def get_display_name(self):
        display_name = self.shift.get_display_name()
        if self.name:
            display_name = f"{self.name} {display_name}"
        return display_name

    def get_html_link(self):
        display_name = self.get_display_name()
        if self.shift.cancelled:
            display_name = format_html(
                '<span aria-label="This shift is cancelled" title="This shift is cancelled"><del>{}</del></span>',
                display_name,
            )
        return get_html_link(self.shift.get_absolute_url(), display_name)

    def get_valid_attendance(self) -> ShiftAttendance:
        if hasattr(self, "valid_attendance"):
            return self.valid_attendance
        self.valid_attendance = self.attendances.with_valid_state().first()
        return self.valid_attendance

    def user_can_attend(self, user):
        if (
            self.get_valid_attendance() is not None
            and self.get_valid_attendance().state
            != ShiftAttendance.State.LOOKING_FOR_STAND_IN
        ):
            # Slot must not be attended yet
            return False

        if self.shift.get_attendances().filter(user=user).with_valid_state().exists():
            # User isn't already registered for this shift
            return False

        if not set(self.required_capabilities.all()).issubset(
            set(user.shift_user_data.capabilities.all())
        ):
            # User must have all required capabilities
            return False

        if not self.shift.is_in_the_future():
            return False

        if self.shift.cancelled:
            return False

        if not hasattr(user, "share_owner") or user.share_owner is None:
            return False

        from tapir.coop.models import MemberStatus

        if (
            user.share_owner.get_member_status(self.shift.start_time)
            != MemberStatus.ACTIVE
        ):
            return False

        return True

    def user_can_self_unregister(self, user: TapirUser) -> bool:
        user_is_registered_to_slot = (
            self.get_valid_attendance() is not None
            and self.get_valid_attendance().user == user
        )
        user_is_not_registered_to_slot_template = (
            self.slot_template is None
            or not hasattr(self.slot_template, "attendance_template")
            or self.slot_template.attendance_template.user != user
        )
        early_enough = (
            self.shift.start_time.date() - timezone.localdate()
        ).days >= Shift.NB_DAYS_FOR_SELF_UNREGISTER
        return (
            user_is_registered_to_slot
            and user_is_not_registered_to_slot_template
            and early_enough
        )

    def user_can_look_for_standin(self, user: TapirUser) -> bool:
        user_is_registered_to_slot = (
            self.get_valid_attendance() is not None
            and self.get_valid_attendance().user == user
        )
        early_enough = (
            self.shift.start_time - timezone.now()
        ).days >= Shift.NB_DAYS_FOR_SELF_LOOK_FOR_STAND_IN
        return user_is_registered_to_slot and early_enough

    def update_attendance_from_template(self):
        """Updates the attendance of this slot.

        This is used so that when people join a regularly-occurring ShiftSlot, future shifts already
        generated can be updated to reflect this change.

        For users leaving, the update has to be done in the view, as we can't know whether the user currently attending
        the slot just unregistered from the regular slot or wants to attend this slot one-time only.
        """

        if not self.slot_template:
            return

        attendance_template = self.slot_template.get_attendance_template()
        if (
            not attendance_template
            or attendance_template.user.shift_user_data.is_currently_exempted_from_shifts(
                self.shift.start_time.date()
            )
        ):
            return

        valid_attendance = self.get_valid_attendance()
        if valid_attendance:
            if valid_attendance.user == attendance_template.user:
                valid_attendance.custom_time = attendance_template.custom_time
                valid_attendance.save()
            return

        attendance = self.attendances.filter(user=attendance_template.user).first()
        if attendance is None:
            attendance = ShiftAttendance(user=attendance_template.user, slot=self)
        attendance.custom_time = attendance_template.custom_time
        attendance.state = ShiftAttendance.State.PENDING
        attendance.save()

    def update_slot_from_template(self):
        self.name = self.slot_template.name
        self.required_capabilities.set(self.slot_template.required_capabilities.all())
        self.warnings = self.slot_template.warnings
        self.save()

    def __str__(self):
        return f"{self.name}, {self.shift} (#{self.id})"


class ShiftAccountEntry(models.Model):
    """ShiftAccountEntry represents and entry to the shift "bank account" of a user.

    Usually, a user will be debited one credit every four weeks and will be credited one for completing their shift.

    Based on the account balance and the dates of the entries, the penalties are calculated. For example, if the
    balance has been -2 for four weeks (TBD, this is just an example), the cooperator's right to shop will be revoked.
    """

    user = models.ForeignKey(
        TapirUser, related_name="shift_account_entries", on_delete=models.CASCADE
    )

    # Value of the transaction, may be negative (for example for missed shifts)
    value = models.IntegerField(blank=False)
    # Date the transaction is debited, credited
    date = models.DateTimeField(blank=False)
    description = models.CharField(blank=True, max_length=255)
    is_from_welcome_session = models.BooleanField(
        blank=False, null=False, default=False
    )
    is_solidarity_used = models.BooleanField(blank=False, null=False, default=False)


class ShiftAttendance(models.Model):
    class Meta:
        ordering = ["slot__shift__start_time"]
        indexes = [models.Index(fields=["slot"]), models.Index(fields=["state"])]

    class ShiftAttendanceQuerySet(models.QuerySet):
        def with_valid_state(self):
            return self.filter(state__in=ShiftAttendance.VALID_STATES)

    objects = ShiftAttendanceQuerySet.as_manager()

    user = models.ForeignKey(
        TapirUser, related_name="shift_attendances", on_delete=models.CASCADE
    )
    slot = models.ForeignKey(
        ShiftSlot, related_name="attendances", on_delete=models.CASCADE
    )
    reminder_email_sent = models.BooleanField(default=False)
    is_solidarity = models.BooleanField(default=False)
    custom_time = models.TimeField(
        blank=False,
        null=True,
        verbose_name=_("Chosen time"),
        help_text=_(
            "This shift lets you choose at what time you come during the day of the shift. "
            "In order to help organising the attendance, please specify when you expect to come."
        ),
    )

    class State(models.IntegerChoices):
        PENDING = 1
        DONE = 2
        CANCELLED = 3
        MISSED = 4
        MISSED_EXCUSED = 5
        LOOKING_FOR_STAND_IN = 6

    VALID_STATES = [
        State.PENDING,
        State.DONE,
        State.LOOKING_FOR_STAND_IN,
    ]

    STATES_WHERE_THE_MEMBER_IS_EXPECTED_TO_SHOW_UP = [
        State.PENDING,
        State.LOOKING_FOR_STAND_IN,
    ]

    state = models.IntegerField(choices=State.choices, default=State.PENDING)

    # Only filled if state is MISSED_EXCUSED
    excused_reason = models.TextField(blank=True)
    last_state_update = models.DateTimeField(null=True)

    account_entry = models.OneToOneField(
        ShiftAccountEntry,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="shift_attendance",
    )

    def __str__(self):
        return f"Member:{self.user} State:{self.get_state_display()} Slot:{self.slot.get_display_name()} (#{self.id})"

    def get_state_display(self):
        return SHIFT_ATTENDANCE_STATES[self.state]

    def is_valid(self):
        return self.state in ShiftAttendance.VALID_STATES

    def get_absolute_url(self):
        return reverse(
            "shifts:update_shift_attendance_state_with_form", args=[self.pk, self.state]
        )

    # helper function for less boilerplate in serialization
    def get_shift(self):
        return self.slot.shift

    def update_shift_account_entry(self, entry_description=""):
        if self.account_entry is not None:
            previous_entry = self.account_entry
            self.account_entry = None
            self.save()
            previous_entry.delete()

        entry_value = None
        if self.state == ShiftAttendance.State.MISSED:
            entry_value = -1
        elif self.state in [
            ShiftAttendance.State.DONE,
            ShiftAttendance.State.MISSED_EXCUSED,
        ]:
            if self.is_solidarity:
                entry_value = 0
            else:
                entry_value = 1

        if entry_value is None:
            return

        is_solidarity_str = "Solidarity" if self.is_solidarity else ""

        description = f"{is_solidarity_str} Shift {SHIFT_ATTENDANCE_STATES[self.state]} {self.slot.get_display_name()} {entry_description}"

        entry = ShiftAccountEntry.objects.create(
            user=self.user,
            value=entry_value,
            date=timezone.now(),
            description=description,
        )
        self.account_entry = entry
        self.save()


@receiver(pre_save, sender=ShiftAttendance)
def on_change(sender, instance: ShiftAttendance, **kwargs):
    if instance.id is None:
        instance.last_state_update = timezone.now()
        return

    previous = sender.objects.get(id=instance.id)
    if previous.state is instance.state:
        return

    instance.last_state_update = timezone.now()


SHIFT_ATTENDANCE_STATES = {
    ShiftAttendance.State.PENDING: _("Pending"),
    ShiftAttendance.State.DONE: _("Attended"),
    ShiftAttendance.State.MISSED: _("Missed"),
    ShiftAttendance.State.MISSED_EXCUSED: _("Excused"),
    ShiftAttendance.State.CANCELLED: _("Cancelled"),
    ShiftAttendance.State.LOOKING_FOR_STAND_IN: _("Looking for a stand-in"),
}


class UpdateShiftAttendanceStateLogEntry(ShiftAttendanceLogEntry):
    template_name = "shifts/log/update_shift_attendance_state_log_entry.html"


class UpdateShiftUserDataLogEntry(UpdateModelLogEntry):
    template_name = "shifts/log/update_shift_user_data_log_entry.html"

    def populate(
        self,
        old_frozen: dict,
        new_frozen: dict,
        tapir_user: TapirUser,
        actor: TapirUser | User | None,
    ):
        return super().populate_base(
            old_frozen=old_frozen,
            new_frozen=new_frozen,
            tapir_user=tapir_user,
            actor=actor,
        )


class ShiftAttendanceMode:
    REGULAR = "regular"
    FLYING = "flying"
    FROZEN = "frozen"


SHIFT_ATTENDANCE_MODE_CHOICES = [
    (ShiftAttendanceMode.REGULAR, _("🏠 ABCD")),
    (ShiftAttendanceMode.FLYING, _("✈ Flying")),
    (ShiftAttendanceMode.FROZEN, _("❄ Frozen")),
]


class ShiftUserDataQuerySet(models.QuerySet):
    def is_covered_by_exemption(self, date=None):
        return self.filter(
            shift_exemptions__in=ShiftExemption.objects.active_temporal(date)
        )


class ShiftUserData(models.Model):
    # We create a ShiftUserData for every TapirUser with the Django Signals mechanism (see create_shift_user_data
    # below). For this reason, we assume TapirUser.shift_user_data to exist in all places in the code. Note that
    # signals do not get triggered by loaddata, so test fixtures need to include ShiftUserData.
    user = models.OneToOneField(
        TapirUser, null=False, on_delete=models.CASCADE, related_name="shift_user_data"
    )

    capabilities = models.ManyToManyField(Capability, through="UserCapability")

    shift_partner = models.OneToOneField(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=False,
        related_name="shift_partner_of",
    )
    is_frozen = models.BooleanField(default=False, verbose_name=_("Is frozen"))

    objects = ShiftUserDataQuerySet.as_manager()

    def get_capabilities_display_name(self):
        capabilities_display = [
            capability_assignment.get_display_name()
            for capability_assignment in self.capability_assignments.select_related(
                "capability"
            ).prefetch_related("capability__capabilitytranslation_set")
        ]

        return ", ".join(capabilities_display)

    def get_upcoming_shift_attendances(self):
        return self.user.shift_attendances.filter(
            slot__shift__start_time__gt=timezone.now()
        ).with_valid_state()

    def get_account_balance(self, at_date: datetime.datetime | None = None):
        entries = self.user.shift_account_entries
        if at_date:
            entries = entries.filter(date__lte=at_date)
        # Might return None if no objects, so "or 0"
        return entries.aggregate(balance=Sum("value"))["balance"] or 0

    def is_balance_ok(self):
        balance = self.get_account_balance()
        # Depending on when the monthly deduction happens, the balance may fluctuate over the month
        return -1 <= balance

    def is_balance_negative(self):
        return self.get_account_balance() < -1

    def is_balance_positive(self):
        return self.get_account_balance() > 0

    def get_available_solidarity_shifts(self):
        return SolidarityShift.objects.filter(is_used_up=False).count()

    def get_used_solidarity_shifts_current_year(self):
        return (
            self.user.shift_account_entries.filter(
                is_solidarity_used=True, date__year=timezone.now().strftime("%Y")
            ).aggregate(Sum("value"))["value__sum"]
            or 0
        )

    def get_current_shift_exemption(self, date=None):
        if not hasattr(self, "shift_exemptions") or self.shift_exemptions is None:
            return None

        for exemption in self.shift_exemptions.all():
            if exemption.is_active(date):
                return exemption
        return None

    def is_currently_exempted_from_shifts(self, date=None):
        return self.get_current_shift_exemption(date) is not None


class CapabilityStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    EXPIRES_SOON = "expires_soon", _("Expires soon")
    EXPIRED = "expired", _("Expired")
    NOT_STARTED = "not_started", _("Not started")


status_classes = {
    CapabilityStatus.ACTIVE: "bg-success",
    CapabilityStatus.EXPIRES_SOON: "bg-warning",
    CapabilityStatus.EXPIRED: "bg-danger",
    CapabilityStatus.NOT_STARTED: "bg-warning",
}


class UserCapabilityQuerySet(models.QuerySet):
    def with_actual_end_date(self):
        # Selects either the end_date of the current active or next UserCapabilityValidity object, if no gap between end-date and next start-date exists
        next_start_date = ExpressionWrapper(
            OuterRef("end_date") + Value(timedelta(days=1)),
            output_field=DateField(),
        )

        next_end_date = (
            UserCapabilityValidity.objects.filter(
                shift_user_data=OuterRef("shift_user_data"),
                capability=OuterRef("capability"),
                start_date=next_start_date,
            )
            .order_by("end_date")
            .values("end_date")[:1]
        )

        latest_validity = (
            UserCapabilityValidity.objects.filter(
                shift_user_data=OuterRef("shift_user_data"),
                capability=OuterRef("capability"),
            )
            .annotate(
                actual_end_date=Coalesce(
                    Subquery(next_end_date, output_field=DateField()),
                    "end_date",
                )
            )
            .order_by("-end_date")
            .values("actual_end_date")[:1]
        )

        return self.annotate(
            actual_end_date=Subquery(latest_validity, output_field=DateField())
        )

    def with_status(self, on_date=None):
        on_date = on_date or timezone.localdate()
        soon_limit = on_date + timedelta(weeks=EXPIRATION_SOON_WEEKS)

        validities = UserCapabilityValidity.objects.filter(
            shift_user_data=OuterRef("shift_user_data"),
            capability=OuterRef("capability"),
        )

        currently_valid = validities.active_temporal(on_date)

        return (
            self.with_actual_end_date()
            .annotate(
                is_currently_valid=Exists(currently_valid),
            )
            .annotate(
                status=Case(
                    When(
                        Q(capability__can_expire=False),
                        then=Value(CapabilityStatus.ACTIVE),
                    ),
                    When(
                        Q(is_currently_valid=True) & Q(actual_end_date__lte=soon_limit),
                        then=Value(CapabilityStatus.EXPIRES_SOON),
                    ),
                    When(
                        Q(is_currently_valid=True),
                        then=Value(CapabilityStatus.ACTIVE),
                    ),
                    default=Value(CapabilityStatus.EXPIRED),
                    output_field=CharField(),
                )
            )
        )


class UserCapability(models.Model):
    shift_user_data = models.ForeignKey(
        ShiftUserData, on_delete=models.CASCADE, related_name="capability_assignments"
    )
    capability = models.ForeignKey(
        Capability,
        on_delete=models.CASCADE,
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserCapabilityQuerySet.as_manager()

    class Meta:
        verbose_name = _("Shift User Capability Assignment")
        verbose_name_plural = _("Shift User Capability Assignments")
        constraints = [
            models.UniqueConstraint(
                fields=["shift_user_data", "capability"],
                name="shiftuserdata_capability_constraint",
            )
        ]

    def __str__(self):
        return f"{self.shift_user_data.user.get_display_name(UserUtils.DISPLAY_NAME_TYPE_FULL)} - {self.capability.get_current_translation().name}"

    @property
    def validity_periods(self):
        return UserCapabilityValidity.objects.filter(
            shift_user_data_id=self.shift_user_data.id,
            capability_id=self.capability.id,
        )

    def get_status_label(self) -> str:
        status_value = (
            UserCapability.objects.with_status()
            .filter(pk=self.pk)
            .values_list("status", flat=True)
            .get()
        )
        return CapabilityStatus(status_value).label

    def get_badge_class(self) -> str:
        status = (
            UserCapability.objects.with_status()
            .filter(pk=self.pk)
            .values_list("status", flat=True)
            .get()
        )
        return status_classes[status]

    def get_display_name(self) -> str:
        name = self.capability.get_current_translation().name
        status = (
            UserCapability.objects.with_status()
            .filter(pk=self.pk)
            .values_list("status", flat=True)
            .get()
        )
        if status == CapabilityStatus.EXPIRES_SOON:
            return f"⚠️ {name}"

        if status != CapabilityStatus.ACTIVE:
            return f"❌ {name}"

        return name

    def get_display_html(self):
        name = self.capability.get_current_translation().name
        status = (
            UserCapability.objects.with_status()
            .filter(pk=self.pk)
            .values_list("status", flat=True)
            .get()
        )

        if status == CapabilityStatus.ACTIVE or not self.capability.can_expire:
            return format_html("{}", name)

        icon = "⚠️" if status == CapabilityStatus.EXPIRES_SOON else "❌"
        tooltip = CapabilityStatus(status).label
        span = format_html('<span title="{}">{} {}</span>', tooltip, icon, name)

        return span


class UserCapabilityValidityQuerySet(DurationModelMixinQuerySet):
    def currently_valid(self):
        on_date = timezone.localdate()
        return self.active_temporal(on_date)


class UserCapabilityValidity(DurationModelMixin, models.Model):
    shift_user_data = models.ForeignKey(
        ShiftUserData,
        on_delete=models.CASCADE,
        related_name="capability_valditiy_periods",
    )
    capability = models.ForeignKey(
        Capability,
        on_delete=models.CASCADE,
        related_name="user_valdidity_periods",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)

    objects = UserCapabilityValidityQuerySet.as_manager()

    class Meta:
        ordering = ["start_date"]
        indexes = [
            models.Index(
                fields=["shift_user_data", "capability"], name="ucv_user_capability_idx"
            )
        ]

    def __str__(self):
        user = self.shift_user_data.user.get_display_name(
            UserUtils.DISPLAY_NAME_TYPE_FULL
        )
        return f"{user} - {self.capability.get_current_translation().name} ({self.start_date} - {self.end_date})"

    def clean(self):
        super().clean()
        if self.capability_id is None:
            return

        if not self.capability.can_expire:
            raise ValidationError(
                _(
                    "For a capability that cannot expire, no start or end date may be set."
                )
            )

    def time_until_expiration(self) -> timedelta | None:
        if self.end_date is None:
            return None

        today = timezone.localdate()
        return self.end_date - today

    def expires_soon(self, weeks: int = 8):
        days_left = self.time_until_expiration()
        return days_left is not None and days_left <= timedelta(weeks=weeks)

    def get_status(self):
        today = timezone.localdate()

        if today < self.start_date:
            return CapabilityStatus.NOT_STARTED

        if self.end_date and today > self.end_date:
            return CapabilityStatus.EXPIRED

        if self.expires_soon():
            return CapabilityStatus.EXPIRES_SOON

        return CapabilityStatus.ACTIVE

    def get_status_label(self) -> str:
        return CapabilityStatus(self.get_status()).label

    def get_badge_class(self) -> str:
        return status_classes[self.get_status()]


def create_shift_user_data(instance: TapirUser, **kwargs):
    if not hasattr(instance, "shift_user_data"):
        ShiftUserData.objects.create(user=instance)


models.signals.post_save.connect(create_shift_user_data, sender=TapirUser)


class ShiftExemption(DurationModelMixin, models.Model):
    shift_user_data = models.ForeignKey(
        ShiftUserData, related_name="shift_exemptions", on_delete=models.CASCADE
    )
    description = models.TextField(_("Description"), null=False, blank=False)

    THRESHOLD_NB_CYCLES_UNREGISTER_FROM_ABCD_SHIFT = 6

    @staticmethod
    def get_attendances_cancelled_by_exemption(
        user: TapirUser, start_date: datetime.date, end_date: datetime.date | None
    ):
        start_time = timezone.make_aware(
            datetime.datetime.combine(start_date, datetime.time(hour=0, minute=0))
        )
        end_time = (
            timezone.make_aware(
                datetime.datetime.combine(end_date, datetime.time(hour=23, minute=59))
            )
            if end_date
            else None
        )

        attendances = ShiftAttendance.objects.filter(
            user=user,
            slot__shift__start_time__gte=start_time,
            state__in=ShiftAttendance.STATES_WHERE_THE_MEMBER_IS_EXPECTED_TO_SHOW_UP,
        )

        if end_time:
            attendances = attendances.filter(slot__shift__end_time__lte=end_time)

        if not ShiftExemption.must_unregister_from_abcd_shift(
            start_date=start_date, end_date=end_date
        ):
            return attendances

        for attendance_template in ShiftAttendanceTemplate.objects.filter(user=user):
            attendances = attendances.union(
                ShiftAttendance.objects.filter(
                    slot__in=attendance_template.slot_template.generated_slots.all(),
                    user=user,
                    slot__shift__start_time__gte=start_time,
                )
            )
        return attendances

    @staticmethod
    def must_unregister_from_abcd_shift(
        start_date: datetime.date, end_date: datetime.date | None
    ):
        # Infinite exemption
        if not end_date:
            return True
        return (
            (end_date - start_date).days
            >= ShiftExemption.THRESHOLD_NB_CYCLES_UNREGISTER_FROM_ABCD_SHIFT * 4 * 7
        )


class CreateExemptionLogEntry(LogEntry):
    start_date = models.DateField(null=False, blank=False)
    end_date = models.DateField(null=True, blank=True, db_index=True)

    template_name = "shifts/log/create_exemption_log_entry.html"

    def populate(
        self,
        start_date: datetime.date,
        end_date: datetime.date | None,
        actor,
        tapir_user,
    ):
        self.start_date = start_date
        self.end_date = end_date
        return super().populate_base(actor=actor, tapir_user=tapir_user)


class UpdateExemptionLogEntry(UpdateModelLogEntry):
    template_name = "shifts/log/update_exemption_log_entry.html"

    def populate(
        self,
        old_frozen: dict,
        new_frozen: dict,
        tapir_user: TapirUser,
        actor: TapirUser | User,
    ):
        return super().populate_base(
            old_frozen=old_frozen,
            new_frozen=new_frozen,
            tapir_user=tapir_user,
            actor=actor,
        )


class ShiftCycleEntry(models.Model):
    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["shift_user_data", "cycle_start_date"],
                name="user_date_constraint",
            )
        ]

    SHIFT_CYCLE_DURATION = 28

    shift_user_data = models.ForeignKey(
        ShiftUserData, related_name="shift_cycle_logs", on_delete=models.CASCADE
    )
    cycle_start_date = models.DateField(_("Cycle start date"), null=False, blank=False)
    shift_account_entry = models.OneToOneField(
        ShiftAccountEntry,
        related_name="shift_cycle_log",
        on_delete=models.SET_NULL,
        null=True,
    )


class SolidarityShift(models.Model):
    shiftAttendance = models.OneToOneField(
        ShiftAttendance,
        on_delete=models.CASCADE,
        primary_key=True,
    )
    is_used_up = models.BooleanField(default=False)
    date_gifted = models.DateField(auto_now_add=True)
    date_used = models.DateField(null=True)


class StaffingStatusChoices(models.TextChoices):
    ALMOST_FULL = "ALMOST_FULL", _("Shift is almost full, only one spot left.")
    FULL = "FULL", _("Shift is full now.")
    UNDERSTAFFED = "UNDERSTAFFED", _("The Shift is understaffed!")
    ALL_CLEAR = "ALL_CLEAR", _("Shift stable: not understaffed, not fully staffed.")
    ATTENDANCE_PLUS = "SLOTS_PLUS", _(
        "One new attendance or more registered, but the shift is neither understaffed nor full or almost full."
    )
    ATTENDANCE_MINUS = "SLOTS_MINUS", _(
        "One attendance or more un-registered, but the shift is neither understaffed nor full or almost full."
    )


def get_staffingstatus_choices():
    return StaffingStatusChoices


def get_staffingstatus_defaults():
    return [StaffingStatusChoices.FULL, StaffingStatusChoices.UNDERSTAFFED]


class ShiftWatch(models.Model):
    user = models.ForeignKey(
        TapirUser, related_name="user_watching_shift", on_delete=models.CASCADE
    )
    shift = models.ForeignKey(Shift, on_delete=models.CASCADE)
    staffing_status = ArrayField(
        models.CharField(max_length=30, choices=get_staffingstatus_choices),
        blank=False,
        default=get_staffingstatus_defaults,
    )

    last_valid_slot_ids = ArrayField(
        models.IntegerField(),
        blank=True,
        default=list,
    )
    last_staffing_status = models.CharField(
        max_length=30,
        null=False,
        blank=False,
        choices=get_staffingstatus_choices,
        default=None,  # https://stackoverflow.com/a/12887154
    )
    recurring_template = models.ForeignKey(
        "RecurringShiftWatch",
        related_name="shift_watches",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
    )

    watched_capabilities = models.ManyToManyField(Capability)

    def __str__(self):
        staffing_statuses = ", ".join(status for status in self.staffing_status)
        watched_caps = ", ".join(
            cap.get_current_translation().name
            for cap in self.watched_capabilities.all()
        )

        return format_html(
            "{} is watching {} for changes of {} (capabilities: {})",
            self.user.username,
            self.shift.get_display_url(),
            staffing_statuses,
            watched_caps,
        )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "shift"],
                name="shift_watch_constraint",
            )
        ]


class RecurringShiftWatch(models.Model):
    """
    class to generate recurring ShiftWatches from.
    """

    user = models.ForeignKey(
        TapirUser, on_delete=models.CASCADE, related_name="shift_recurring_watch"
    )
    shift_templates = models.ManyToManyField(ShiftTemplate, blank=True)

    shift_template_group = ArrayField(
        models.CharField(
            max_length=255,
        ),
        blank=True,
        default=list,
    )

    weekdays = ArrayField(
        models.IntegerField(blank=True, null=True, choices=WEEKDAY_CHOICES),
        blank=True,
        default=list,
    )
    staffing_status = ArrayField(
        models.CharField(max_length=30, choices=get_staffingstatus_choices),
        blank=False,
        default=get_staffingstatus_defaults,
    )

    watched_capabilities = models.ManyToManyField(Capability)


class TeamleaderPageContentStatus(models.TextChoices):
    LIVE = "live", _("Live")
    DRAFT = "draft", _("Draft")


class TeamleaderPageContent(models.Model):
    content = models.TextField()
    status = models.CharField(choices=TeamleaderPageContentStatus, unique=True)
    updated_on = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(TapirUser, on_delete=models.PROTECT)

    def __str__(self) -> str:
        return f"Status: {self.status}, Content:{self.content}"
