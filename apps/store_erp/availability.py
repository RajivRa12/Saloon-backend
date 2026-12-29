import datetime as dt
from django.db.models import Q
from django.core.cache import cache
from django.utils import timezone
from apps.core.models import (
    Professional, ProfessionalShift, ProfessionalTimeOff, ProfessionalLinkStatus,
    AppointmentSlot, AppointmentSlotStatus, Resource, StoreServiceOutletOverride,
    ResourceType, SlotHold, SlotHoldStatus,
)
SLOT_GRANULARITY_MINUTES = 15
AVAILABILITY_CACHE_TTL_SECONDS = 30
def _availability_version_key(outlet_id):
    return f"availability_version:{outlet_id}"
def get_availability_version(outlet_id):
    return cache.get(_availability_version_key(outlet_id), 1)
def bump_availability_version(outlet_id):
    if not outlet_id:
        return
    key = _availability_version_key(outlet_id)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 2)
def availability_cache_key(outlet_id, service_id, date_str, professional_id=None):
    version = get_availability_version(outlet_id)
    return f"availability:{outlet_id}:{version}:{service_id}:{date_str}:{professional_id or 'any'}"
def service_duration_and_buffers(store_service, outlet):
    override = StoreServiceOutletOverride.objects.filter(store_service=store_service, outlet=outlet).first()
    duration_min = override.duration_min if override else store_service.duration_min
    canonical = store_service.canonical_service
    buffer_before = canonical.buffer_before_min if canonical else 0
    buffer_after = canonical.buffer_after_min if canonical else 0
    skill_tag = canonical.skill_tag if canonical else None
    resource_type = canonical.resource_type if canonical else ResourceType.NONE
    return duration_min, buffer_before, buffer_after, skill_tag, resource_type
def service_price_paise(store_service, outlet):
    override = StoreServiceOutletOverride.objects.filter(store_service=store_service, outlet=outlet).first()
    return override.price_paise if override else store_service.default_price_paise
def eligible_professionals(outlet, skill_tag, professional_id=None):
    if not outlet:
        return Professional.objects.none()
    qs = Professional.objects.filter(
        outlet=outlet, is_bookable=True, link_status=ProfessionalLinkStatus.ACCEPTED
    )
    if professional_id:
        qs = qs.filter(id=professional_id)
    if skill_tag:
        skill_qs = qs.filter(skills__skill_tag=skill_tag)
        if skill_qs.exists():
            return skill_qs.distinct()
    if qs.exists():
        return qs.distinct()

    if not professional_id:
        fallback_qs = Professional.objects.filter(outlet=outlet, is_bookable=True)
        if skill_tag:
            skill_fb = fallback_qs.filter(skills__skill_tag=skill_tag)
            if skill_fb.exists():
                return skill_fb.distinct()
        if fallback_qs.exists():
            return fallback_qs.distinct()

    return Professional.objects.none()
from zoneinfo import ZoneInfo

def get_outlet_timezone(outlet):
    if outlet and hasattr(outlet, 'legacy_stores'):
        legacy = outlet.legacy_stores.first()
        if legacy and getattr(legacy, 'timezone', None):
            try:
                return ZoneInfo(legacy.timezone)
            except Exception:
                pass
    return ZoneInfo('Asia/Kolkata')

def _legacy_day_window(outlet, the_date):
    legacy = outlet.legacy_stores.first() if outlet and hasattr(outlet, 'legacy_stores') else None
    wh = getattr(legacy, 'working_hours', None) if legacy else None
    if not isinstance(wh, dict) or not wh:
        return None
    day_key = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'][the_date.weekday()]
    raw = wh.get(day_key) or wh.get(day_key.upper()) or wh.get('default')
    if not isinstance(raw, str) or not raw.strip():
        return None
    if 'closed' in raw.lower():
        return 'CLOSED'
    import re
    m = re.match(r'^\s*(.+?)\s*[-–]\s*(.+?)\s*$', raw)
    if not m:
        return None
    def _parse_t(val):
        val = val.strip().upper()
        for fmt in ('%I:%M %p', '%I %p', '%H:%M'):
            try:
                return dt.datetime.strptime(val, fmt).time()
            except ValueError:
                pass
        return None
    t_open, t_close = _parse_t(m.group(1)), _parse_t(m.group(2))
    if t_open and t_close and t_close > t_open:
        return (t_open, t_close)
    return None

def _shift_windows(professional, outlet, the_date):
    legacy_bounds = _legacy_day_window(outlet, the_date)
    if legacy_bounds == 'CLOSED':
        return []
    weekday = the_date.weekday()
    shifts = ProfessionalShift.objects.filter(
        professional=professional, outlet=outlet, weekday=weekday, effective_from__lte=the_date
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=the_date))
    tz = get_outlet_timezone(outlet)
    store_open = (outlet.opening_time if outlet and outlet.opening_time else None)
    store_close = (outlet.closing_time if outlet and outlet.closing_time else None)
    if isinstance(legacy_bounds, tuple):
        if store_open is None or legacy_bounds[0] > store_open:
            store_open = legacy_bounds[0]
        if store_close is None or legacy_bounds[1] < store_close:
            store_close = legacy_bounds[1]
    windows = []
    for shift in shifts:
        start_time = shift.start_time
        end_time = shift.end_time
        if store_open and start_time < store_open:
            start_time = store_open
        if store_close and end_time > store_close:
            end_time = store_close
        if end_time > start_time:
            start = timezone.make_aware(dt.datetime.combine(the_date, start_time), tz)
            end = timezone.make_aware(dt.datetime.combine(the_date, end_time), tz)
            if end > start:
                windows.append((start, end))

    if not windows:
        open_time = store_open or dt.time(9, 0)
        close_time = store_close or dt.time(21, 0)
        if close_time > open_time:
            start = timezone.make_aware(dt.datetime.combine(the_date, open_time), tz)
            end = timezone.make_aware(dt.datetime.combine(the_date, close_time), tz)
            windows.append((start, end))

    return windows
def _subtract_interval(windows, busy_start, busy_end):
    result = []
    for start, end in windows:
        if busy_end <= start or busy_start >= end:
            result.append((start, end))
            continue
        if busy_start > start:
            result.append((start, busy_start))
        if busy_end < end:
            result.append((busy_end, end))
    return result
def _professional_busy_intervals(professional, day_start, day_end, exclude_booking_id=None):
    """A room reserves duration + buffer_after (cleanup) — see resource_free
    and its buffer-padded callers. A professional is only locked for the
    exact appointment duration; buffers are a room-cleanup concern, not a
    professional-availability one."""
    intervals = []
    for t in ProfessionalTimeOff.objects.filter(
        professional=professional, start_at__lt=day_end, end_at__gt=day_start
    ):
        intervals.append((t.start_at, t.end_at))
    slot_qs = AppointmentSlot.objects.filter(
        professional=professional,
        status__in=[AppointmentSlotStatus.SCHEDULED, AppointmentSlotStatus.STARTED, AppointmentSlotStatus.DONE],
        slot_start__lt=day_end, slot_end__gt=day_start,
    )
    if exclude_booking_id:
        slot_qs = slot_qs.exclude(booking_id=exclude_booking_id)
    for s in slot_qs:
        intervals.append((s.slot_start, s.slot_end))
    for h in SlotHold.objects.filter(
        professional=professional, status=SlotHoldStatus.HELD, expires_at__gt=timezone.now(),
        slot_start__lt=day_end, slot_end__gt=day_start,
    ):
        intervals.append((h.slot_start, h.slot_end))
    return intervals
def free_windows_for_professional(professional, outlet, the_date, duration_min, buffer_before, buffer_after, exclude_booking_id=None):
    windows = _shift_windows(professional, outlet, the_date)
    if not windows:
        return []
    day_start = min(w[0] for w in windows)
    day_end = max(w[1] for w in windows)
    for busy_start, busy_end in _professional_busy_intervals(professional, day_start, day_end, exclude_booking_id=exclude_booking_id):
        windows = _subtract_interval(windows, busy_start, busy_end)
    return [(s, e) for s, e in windows if (e - s).total_seconds() / 60 >= duration_min]
def resource_free(outlet, resource_type, start, end, exclude_booking_id=None):
    resources = Resource.objects.filter(outlet=outlet, resource_type=resource_type, is_bookable=True)
    if not resources.exists():
        return True
    busy_slot_qs = AppointmentSlot.objects.filter(
        resource__in=resources,
        status__in=[AppointmentSlotStatus.SCHEDULED, AppointmentSlotStatus.STARTED, AppointmentSlotStatus.DONE],
        slot_start__lt=end, slot_end__gt=start,
    )
    if exclude_booking_id:
        busy_slot_qs = busy_slot_qs.exclude(booking_id=exclude_booking_id)
    busy_resource_ids = set(busy_slot_qs.values_list('resource_id', flat=True))
    busy_resource_ids |= set(
        SlotHold.objects.filter(
            resource__in=resources, status=SlotHoldStatus.HELD, expires_at__gt=timezone.now(),
            slot_start__lt=end, slot_end__gt=start,
        ).values_list('resource_id', flat=True)
    )
    return resources.exclude(id__in=busy_resource_ids).exists()
def outlet_open_windows(outlet, the_date):
    """Store-level operating windows for the_date (returns [] if explicitly closed)."""
    legacy_bounds = _legacy_day_window(outlet, the_date)
    if legacy_bounds == 'CLOSED':
        return []
    tz = get_outlet_timezone(outlet)
    store_open = (outlet.opening_time if outlet and outlet.opening_time else None)
    store_close = (outlet.closing_time if outlet and outlet.closing_time else None)
    if isinstance(legacy_bounds, tuple):
        if store_open is None or legacy_bounds[0] > store_open:
            store_open = legacy_bounds[0]
        if store_close is None or legacy_bounds[1] < store_close:
            store_close = legacy_bounds[1]
    open_time = store_open or dt.time(9, 0)
    close_time = store_close or dt.time(21, 0)
    if close_time <= open_time:
        return []
    start = timezone.make_aware(dt.datetime.combine(the_date, open_time), tz)
    end = timezone.make_aware(dt.datetime.combine(the_date, close_time), tz)
    return [(start, end)]


def compute_availability(outlet, store_service, the_date, professional_id=None, exclude_booking_id=None, duration_override_min=None):
    duration_min, buffer_before, buffer_after, skill_tag, resource_type = service_duration_and_buffers(store_service, outlet)
    if duration_override_min and duration_override_min > 0:
        duration_min = int(duration_override_min)
    professionals = list(eligible_professionals(outlet, skill_tag, professional_id))
    step = dt.timedelta(minutes=SLOT_GRANULARITY_MINUTES)
    slot_map = {}
    now = timezone.now()
    if professionals:
        for professional in professionals:
            for win_start, win_end in free_windows_for_professional(professional, outlet, the_date, duration_min, buffer_before, buffer_after, exclude_booking_id=exclude_booking_id):
                candidate = win_start + dt.timedelta(minutes=buffer_before)
                latest_start = win_end - dt.timedelta(minutes=duration_min + buffer_after)
                while candidate <= latest_start:
                    slot_end = candidate + dt.timedelta(minutes=duration_min)
                    if candidate <= now:
                        candidate += step
                        continue
                    if resource_type != ResourceType.NONE and not resource_free(outlet, resource_type, candidate, slot_end + dt.timedelta(minutes=buffer_after), exclude_booking_id=exclude_booking_id):
                        candidate += step
                        continue
                    entry = slot_map.setdefault(candidate.isoformat(), {"start": candidate, "end": slot_end, "professionals": []})
                    entry["professionals"].append(professional)
                    candidate += step
    elif not professional_id:
        for win_start, win_end in outlet_open_windows(outlet, the_date):
            candidate = win_start + dt.timedelta(minutes=buffer_before)
            latest_start = win_end - dt.timedelta(minutes=duration_min + buffer_after)
            while candidate <= latest_start:
                slot_end = candidate + dt.timedelta(minutes=duration_min)
                if candidate <= now:
                    candidate += step
                    continue
                if resource_type != ResourceType.NONE and not resource_free(outlet, resource_type, candidate, slot_end + dt.timedelta(minutes=buffer_after), exclude_booking_id=exclude_booking_id):
                    candidate += step
                    continue
                slot_map.setdefault(candidate.isoformat(), {"start": candidate, "end": slot_end, "professionals": []})
                candidate += step
    return duration_min, sorted(slot_map.values(), key=lambda e: e["start"])
