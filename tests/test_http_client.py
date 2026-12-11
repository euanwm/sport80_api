""" Offline checks for the paging logic, no network needed """
import pytest
from sport80.sport80_http_client import SportEightyHTTP


class FakeResponse:
    """ Stands in for requests.Response """
    ok = True

    def __init__(self, body=None, url=""):
        self.body = body
        self.url = url

    def json(self):
        """ Same as requests.Response.json """
        return self.body

    def raise_for_status(self):
        """ Every fake response is a 200 """


class FakeSession:
    """ Replays the queued responses and records the URLs asked for """

    def __init__(self, *responses):
        self.responses = list(responses)
        self.urls = []

    def post(self, url, **_):
        """ Same as requests.Session.post """
        self.urls.append(url)
        return self.responses.pop(0)

    get = post


def client_with(*responses, return_dict=True) -> SportEightyHTTP:
    """ Builds a client around a fake session, skipping the network calls in __init__ """
    client = SportEightyHTTP.__new__(SportEightyHTTP)
    client.http_session = FakeSession(*responses)
    client.domain = "https://example.invalid"
    client.domain_env = {"RANKINGS_DOMAIN_URL": "https://rankings.example.invalid"}
    client.standard_headers = {}
    client.return_dict = return_dict
    return client


def test_event_index_is_one_request():
    """ The listing drifts between pages, so it must never be walked page by page """
    client = client_with(FakeResponse({"total": 2, "data": [{"id": 1}, {"id": 2}],
                                       "next_page_url": "must-not-be-followed"}))
    assert client.get_event_index(2023) == {0: {"id": 1}, 1: {"id": 2}}
    assert len(client.http_session.urls) == 1


def test_event_index_short_page_raises():
    """ Fail loudly rather than silently drop events """
    client = client_with(FakeResponse({"total": 3, "data": [{"id": 1}], "next_page_url": None}))
    with pytest.raises(RuntimeError):
        client.get_event_index(2023)


def test_upcoming_events_follows_next_page():
    """ Every page of upcoming events is collected """
    client = client_with(FakeResponse({"data": [{"id": "1"}], "next_page_url": "https://next"}),
                         FakeResponse({"data": [{"id": "2"}], "next_page_url": None}))
    assert client.get_upcoming_events() == {0: {"id": "1"}, 1: {"id": "2"}}
    assert client.http_session.urls[1] == "https://next"


def test_start_list_resolves_stage_and_pages():
    """ The stage id comes from the redirect, then pages are pulled until total is reached """
    client = client_with(FakeResponse(url="https://example.invalid/public/events/7/entries/9?bl="),
                         FakeResponse({"total": 2, "data": [{"name": "a"}]}),
                         FakeResponse({"total": 2, "data": [{"name": "b"}]}),
                         return_dict=False)
    assert client.get_start_list("7") == [["name"], ["a"], ["b"]]
    assert client.http_session.urls[1:] == [
        "https://example.invalid/api/public/events/datatable/7/entries/9?data=1&p=0&l=100",
        "https://example.invalid/api/public/events/datatable/7/entries/9?data=1&p=1&l=100"]


def test_empty_start_list():
    """ No entries is an empty result, not a crash """
    client = client_with(FakeResponse(url="https://example.invalid/public/events/7/entries/9"),
                         FakeResponse({"total": 0, "data": []}), return_dict=False)
    assert client.get_start_list("7") == {}
