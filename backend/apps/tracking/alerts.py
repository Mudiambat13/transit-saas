"""Alertes d'exploitation calculées à la demande : retard au départ, signal GPS perdu, arrivée dépassée.

Aucune coordonnée de destination n'étant connue, l'heure d'arrivée projetée n'est pas déduite de la position :
elle vaut l'arrivée prévue du voyage, décalée du retard réel au départ (heure de clôture de l'embarquement).
"""
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.trips.models import Trip, TripStatus

from .models import LocationPoint, TrackingSession

DEFAULT_GRACE_MINUTES = 15      # tolérance avant de parler de retard au départ / à l'arrivée
DEFAULT_SILENCE_MINUTES = 10    # silence GPS avant alerte
CRITICAL_AFTER = timedelta(minutes=60)
LOOKBACK = timedelta(days=3)
SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


def thresholds(tenant):
    s = tenant.settings or {}

    def num(key, default):
        try:
            return max(0, int(s.get(key, default)))
        except (TypeError, ValueError):
            return default
    return timedelta(minutes=num("late_departure_grace_minutes", DEFAULT_GRACE_MINUTES)), timedelta(minutes=num("gps_silence_minutes", DEFAULT_SILENCE_MINUTES))


def departure_delay(trip, now=None):
    """Retard au départ : réel si le bus est parti (embarquement clôturé), sinon écoulé depuis l'heure prévue. Jamais négatif."""
    now = now or timezone.now()
    if trip.status in (TripStatus.CLOSED, TripStatus.COMPLETED) and trip.closed_at:
        return max(timedelta(0), trip.closed_at - trip.departure_at)
    if trip.status in (TripStatus.OPEN, TripStatus.BOARDING):
        return max(timedelta(0), now - trip.departure_at)
    return timedelta(0)


def projected_arrival(trip):
    if not trip.arrival_estimated_at:
        return None
    if trip.status in (TripStatus.CLOSED, TripStatus.COMPLETED) and trip.closed_at:
        return trip.arrival_estimated_at + departure_delay(trip)
    return trip.arrival_estimated_at


def _minutes(delta):
    return max(0, int(delta.total_seconds() // 60))


def _human(delta):
    m = _minutes(delta)
    return f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min"


def trip_alerts(trip, *, now, grace, silence, session=None, last_point=None, tz="UTC"):
    local = lambda dt: dt.astimezone(ZoneInfo(tz)).strftime("%H:%M")  # noqa: E731
    base = {"trip_id": trip.id, "reference": trip.reference, "route": f"{trip.origin} → {trip.destination}", "bus": trip.bus.plate}
    out = []

    def add(kind, severity, message, since=None, minutes=None):
        out.append({**base, "kind": kind, "severity": severity, "message": message, "since": since, "minutes": minutes})

    if trip.status in (TripStatus.OPEN, TripStatus.BOARDING):
        late = now - trip.departure_at
        if late >= grace:
            add("late_departure", "critical" if late >= CRITICAL_AFTER else "warning",
                f"Départ prévu à {local(trip.departure_at)} : {_human(late)} de retard.", trip.departure_at, _minutes(late))
    if trip.status == TripStatus.CLOSED:
        delay = departure_delay(trip)
        eta = projected_arrival(trip)
        if delay >= grace:
            add("departed_late", "info", f"Parti avec {_human(delay)} de retard.", trip.closed_at, _minutes(delay))
        if eta and now - eta >= grace:
            over = now - eta
            add("late_arrival", "critical" if over >= CRITICAL_AFTER else "warning",
                f"Arrivée attendue vers {local(eta)} : dépassée de {_human(over)}.", eta, _minutes(over))
        if session is None:
            add("no_tracking", "warning", "Le bus est parti sans suivi GPS actif.", trip.closed_at)
        else:
            ref = last_point.recorded_at if last_point else session.started_at
            quiet = now - ref
            if quiet >= silence:
                add("gps_silence", "critical" if quiet >= 3 * silence else "warning",
                    f"Aucun signal GPS depuis {_human(quiet)}." if last_point else f"Suivi démarré il y a {_human(quiet)} mais aucune position reçue.",
                    ref, _minutes(quiet))
    return out


def tenant_alerts(tenant, trips_qs, now=None):
    """Alertes de tous les voyages (déjà filtrés par périmètre) en cours ou en retard, triées par gravité."""
    now = now or timezone.now()
    grace, silence = thresholds(tenant)
    trips = list(
        trips_qs.filter(status__in=[TripStatus.OPEN, TripStatus.BOARDING, TripStatus.CLOSED], departure_at__gte=now - LOOKBACK)
        .select_related("bus")
    )
    ids = [t.id for t in trips]
    sessions = {s.trip_id: s for s in TrackingSession.objects.filter(trip_id__in=ids, ended_at__isnull=True)}
    last = {}
    for tid in sessions:
        p = LocationPoint.objects.filter(trip_id=tid, suspect=False).order_by("-recorded_at").first()
        if p:
            last[tid] = p
    alerts = []
    for t in trips:
        alerts += trip_alerts(t, now=now, grace=grace, silence=silence, session=sessions.get(t.id), last_point=last.get(t.id), tz=tenant.timezone)
    alerts.sort(key=lambda a: (SEVERITY_ORDER[a["severity"]], -(a["minutes"] or 0)))
    return alerts
