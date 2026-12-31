"""Alertes d'exploitation : retard au départ, silence GPS, arrivée dépassée, ETA passagers, isolation."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from apps.tracking import alerts, services
from apps.tracking.models import LocationPoint, TrackingSession

URL = "/api/v1/alerts/"


def _kinds(client):
    return {(a["reference"], a["kind"]): a for a in client.get(URL).json()["alerts"]}


def _depart(trip, *, planned_ago, left_ago, eta_in=None):
    """Voyage parti (embarquement clôturé) : prévu il y a `planned_ago`, réellement parti il y a `left_ago`."""
    now = timezone.now()
    trip.status = "CLOSED"
    trip.departure_at = now - planned_ago
    trip.closed_at = now - left_ago
    trip.arrival_estimated_at = now + eta_in if eta_in is not None else None
    trip.save()
    return trip


def _track(trip, last_seen_ago=None):
    s = TrackingSession.objects.create(tenant=trip.tenant, trip=trip, token_hash=f"h{trip.id}", device_label="tel")
    if last_seen_ago is not None:
        LocationPoint.objects.create(tenant=trip.tenant, session=s, trip=trip, lat=-11.6, lon=27.4, recorded_at=timezone.now() - last_seen_ago)
    return s


def test_late_departure_alert_only_after_the_grace_period(world_a):
    soon = world_a.new_trip(status="OPEN", ref="V-SOON", hours=0)
    soon.departure_at = timezone.now() - timedelta(minutes=5)
    soon.save()
    late = world_a.new_trip(status="BOARDING", ref="V-LATE", hours=0)
    late.departure_at = timezone.now() - timedelta(minutes=25)
    late.save()
    very = world_a.new_trip(status="OPEN", ref="V-VERY", hours=0)
    very.departure_at = timezone.now() - timedelta(minutes=90)
    very.save()
    k = _kinds(world_a.admin_c)
    assert ("V-SOON", "late_departure") not in k
    assert k[("V-LATE", "late_departure")]["severity"] == "warning" and k[("V-LATE", "late_departure")]["minutes"] in (25, 26)
    assert k[("V-VERY", "late_departure")]["severity"] == "critical"
    assert "de retard" in k[("V-LATE", "late_departure")]["message"]
    first = world_a.admin_c.get(URL).json()["alerts"][0]
    assert first["reference"] == "V-VERY"  # le plus grave d'abord


def test_future_and_draft_trips_raise_nothing(world_a):
    world_a.new_trip(status="OPEN", ref="V-FUT", hours=5)
    d = world_a.new_trip(status="DRAFT", ref="V-DRAFT", hours=0)
    d.departure_at = timezone.now() - timedelta(hours=3)
    d.save()
    assert world_a.admin_c.get(URL).json()["alerts"] == []


def test_departed_trip_without_gps_and_with_silent_gps(world_a):
    a = _depart(world_a.new_trip(ref="V-NOGPS", hours=0), planned_ago=timedelta(hours=1), left_ago=timedelta(hours=1))
    b = _depart(world_a.new_trip(ref="V-QUIET", hours=0), planned_ago=timedelta(hours=1), left_ago=timedelta(hours=1))
    c = _depart(world_a.new_trip(ref="V-OK", hours=0), planned_ago=timedelta(hours=1), left_ago=timedelta(hours=1))
    _track(b, last_seen_ago=timedelta(minutes=12))
    _track(c, last_seen_ago=timedelta(minutes=1))
    k = _kinds(world_a.admin_c)
    assert ("V-NOGPS", "no_tracking") in k
    assert k[("V-QUIET", "gps_silence")]["severity"] == "warning" and "12 min" in k[("V-QUIET", "gps_silence")]["message"]
    assert ("V-OK", "gps_silence") not in k and ("V-OK", "no_tracking") not in k
    assert a.id and c.id


def test_silence_threshold_is_configurable_per_company(world_a):
    t = _depart(world_a.new_trip(ref="V-Q", hours=0), planned_ago=timedelta(hours=1), left_ago=timedelta(hours=1))
    _track(t, last_seen_ago=timedelta(minutes=12))
    assert ("V-Q", "gps_silence") in _kinds(world_a.admin_c)
    r = world_a.admin_c.patch("/api/v1/company/profile/", {"settings": {"gps_silence_minutes": 30}}, format="json")
    assert r.status_code == 200
    assert ("V-Q", "gps_silence") not in _kinds(world_a.admin_c)


def test_departure_delay_shifts_the_projected_arrival_and_flags_overdue_trips(world_a):
    # Prévu à 6 h de route : parti avec 40 min de retard, l'arrivée projetée est décalée d'autant.
    t = world_a.new_trip(ref="V-ETA", hours=0)
    now = timezone.now()
    t.status, t.departure_at, t.closed_at = "CLOSED", now - timedelta(hours=7), now - timedelta(hours=6, minutes=20)
    t.arrival_estimated_at = t.departure_at + timedelta(hours=6)
    t.save()
    assert alerts.departure_delay(t) == timedelta(minutes=40)
    assert alerts.projected_arrival(t) == t.arrival_estimated_at + timedelta(minutes=40)
    _track(t, last_seen_ago=timedelta(minutes=1))
    k = _kinds(world_a.admin_c)
    assert ("V-ETA", "departed_late") in k
    # arrivée projetée = il y a 20 min : au-delà de la tolérance de 15 min
    over = k[("V-ETA", "late_arrival")]
    assert over["severity"] == "warning" and over["minutes"] in (20, 21)


def test_public_page_shows_delay_and_projected_arrival_but_nothing_sensitive(world_a):
    t = world_a.new_trip(ref="V-PUB", hours=0)
    now = timezone.now()
    t.status, t.departure_at, t.closed_at = "CLOSED", now - timedelta(hours=1), now - timedelta(minutes=30)
    t.arrival_estimated_at = now + timedelta(hours=5)
    t.save()
    services.ensure_tracking_code(t)
    body = APIClient().get(f"/api/v1/public/track/{t.tracking_code}/").json()
    assert body["delay_minutes"] == 30
    assert body["arrival_estimated_at"] is not None
    assert "gps_silence" not in str(body) and world_a.bus.plate not in str(body)
    t.status = "COMPLETED"
    t.save()
    done = APIClient().get(f"/api/v1/public/track/{t.tracking_code}/").json()
    assert done["delay_minutes"] == 0 and done["arrival_estimated_at"] is None


def test_alerts_are_isolated_by_company_and_scoped_to_the_agency(world_a, world_b):
    late = world_a.new_trip(status="OPEN", ref="V-A", hours=0)
    late.departure_at = timezone.now() - timedelta(hours=2)
    late.save()
    assert any(a["reference"] == "V-A" for a in world_a.admin_c.get(URL).json()["alerts"])
    assert world_b.admin_c.get(URL).json()["alerts"] == []  # autre compagnie : rien
    # Un agent de billetterie n'a pas la permission de suivi ; un responsable d'une autre agence ne voit pas ce voyage.
    from apps.agencies.models import Agency
    from apps.accounts.models import Role
    from tests.conftest import client_for, make_user
    other = Agency.objects.create(tenant=world_a.tenant, name="Autre agence", city="Kolwezi")
    mgr = client_for(make_user(world_a.tenant, Role.AGENCY_MANAGER, "m2@a.test", agency=other))
    assert mgr.get(URL).json()["alerts"] == []
    assert APIClient().get(URL).status_code in (401, 403)
