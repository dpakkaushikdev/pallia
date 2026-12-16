"""The Intellicar client (the trackers in the cabs): the token, the calls, and what it makes of the replies.

Nothing here reaches Intellicar: every test answers for it. What is checked is what the documentation promises
(https://docs.intellicar.in/standard-api): times as UTC epoch milliseconds, the token in the body of every
call, a reply that is only good when ``status`` is SUCCESS, and the fleet's distance in one call.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.services import intellicar


@pytest.fixture()
def calls(monkeypatch):
    """Answers for Intellicar: each call is kept, and the next answer comes off the list set by the test."""
    made: list[tuple[str, dict]] = []
    answers: list[object] = []

    def fake_post(path, body):
        made.append((path, body))
        if path.endswith("gettoken"):
            return {"status": "SUCCESS", "data": {"token": "a-token", "username": "fleet"}}
        answer = answers.pop(0) if answers else None
        if isinstance(answer, Exception):
            raise answer
        return {"status": "SUCCESS", "data": answer}

    monkeypatch.setattr(intellicar, "_post", fake_post)
    monkeypatch.setattr(intellicar, "_token", None)
    monkeypatch.setattr(intellicar.settings, "intellicar_username", "fleet")
    monkeypatch.setattr(intellicar.settings, "intellicar_password", "secret")
    return made, answers


def test_a_time_goes_as_utc_epoch_milliseconds_and_comes_back():
    when = datetime(2026, 12, 16, 9, 30, tzinfo=timezone.utc)
    assert intellicar.epoch_ms(when) == 1797413400000
    # A time with no zone is taken as UTC, as the rest of the app keeps its times.
    assert intellicar.epoch_ms(datetime(2026, 12, 16, 9, 30)) == intellicar.epoch_ms(when)
    assert intellicar.from_epoch_ms(1797413400000) == datetime(2026, 12, 16, 9, 30)
    assert intellicar.from_epoch_ms(None) is None and intellicar.from_epoch_ms("later") is None


def test_the_token_is_asked_for_once_and_carried_by_every_call(calls):
    made, answers = calls
    answers += [[{"vehicleno": "DL1ZC5740"}], [{"vehicleno": "DL1ZC5740"}]]
    assert intellicar.list_vehicles() == ["DL1ZC5740"]
    assert intellicar.list_vehicles() == ["DL1ZC5740"]
    assert [path for path, _ in made].count("/api/standard/gettoken") == 1
    assert all(body.get("token") == "a-token" for path, body in made if not path.endswith("gettoken"))


def test_nothing_is_asked_without_a_username_and_password(monkeypatch):
    monkeypatch.setattr(intellicar, "_token", None)
    monkeypatch.setattr(intellicar.settings, "intellicar_username", "")
    monkeypatch.setattr(intellicar.settings, "intellicar_password", "")
    assert intellicar.is_configured() is False
    with pytest.raises(intellicar.IntellicarError, match="not set"):
        intellicar.token()


def test_the_whole_fleet_s_distance_comes_in_one_call(calls):
    """24 history calls a vehicle a day: a day's running must never be asked vehicle by vehicle."""
    made, answers = calls
    answers.append([{"vehicleno": "DL1ZC5740", "distance": 142.5}, {"vehicleno": "HR26DQ1234", "distance": "0"},
                    {"distance": 9}, {"vehicleno": "HR55AM9641", "distance": "not a number"}])
    start = datetime(2026, 12, 15)
    found = intellicar.distance_bulk(start, start + timedelta(days=1))
    assert found == {"DL1ZC5740": 142.5, "HR26DQ1234": 0.0}   # a row with no vehicle or a bad number is left out
    [(path, body)] = [one for one in made if not one[0].endswith("gettoken")]
    assert path == "/api/standard/getdistancebulk"
    assert body["starttime"] == intellicar.epoch_ms(start) and "vehicleno" not in body


def test_one_vehicle_s_day_gives_the_odometer_and_the_trail(calls):
    made, answers = calls
    answers += [{"distance": 38.2, "startodo": 101234, "endodo": 101272, "lastignon": 1797413400000},
                [{"lat": 28.52, "lng": 77.18, "speed": 42}, "not a row"]]
    start, end = datetime(2026, 12, 15, 2, 30), datetime(2026, 12, 15, 14, 0)
    assert intellicar.distance_travelled("DL1ZC5740", start, end)["endodo"] == 101272
    assert intellicar.gps_history("DL1ZC5740", start, end) == [{"lat": 28.52, "lng": 77.18, "speed": 42}]
    bodies = [body for path, body in made if not path.endswith("gettoken")]
    assert all(b["starttime"] == intellicar.epoch_ms(start) and b["endtime"] == intellicar.epoch_ms(end) for b in bodies)


class _Reply:
    def __init__(self, status, text):
        self.status, self._text = status, text

    def read(self):
        return self._text.encode()


class _Connection:
    """Stands in for the HTTPS connection, so the real _post does the reading and the complaining."""
    answer = None

    def __init__(self, host, timeout=None):
        self.host = host

    def request(self, method, path, body=None, headers=None):
        self.path = path

    def getresponse(self):
        return _Connection.answer

    def close(self):
        pass


@pytest.mark.parametrize("status, text, says", [
    (200, '{"status": "FAILURE", "err": "VEHICLE_NOT_FOUND", "msg": "No such vehicle"}', "No such vehicle"),
    (429, "slow down", "daily limit"),
    (401, "no", "refused the sign-in"),
    (200, "<html>down</html>", "not JSON"),
])
def test_what_intellicar_refuses_is_said_plainly(monkeypatch, status, text, says):
    monkeypatch.setattr(intellicar.http.client, "HTTPSConnection", _Connection)
    monkeypatch.setattr(intellicar, "CALL_GAP_SECONDS", 0)
    _Connection.answer = _Reply(status, text)
    with pytest.raises(intellicar.IntellicarError, match=says):
        intellicar._post("/api/standard/getlastgpsstatus", {"vehicleno": "XX00XX0000"})


def test_the_battery_of_an_electric_cab_is_read(calls):
    made, answers = calls
    answers.append({"soc": {"value": 64, "time": 1797413400000}, "battery_temp": {"value": 31}})
    assert intellicar.latest_can("DL1ZC5740")["soc"]["value"] == 64
    assert [path for path, _ in made][-1] == "/api/standard/getlatestcan"
