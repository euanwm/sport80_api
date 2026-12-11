""" Busy backend shit """
import logging
import json
import re
from datetime import date
from urllib.parse import urljoin, urlsplit
from typing import Union, Optional
import requests

from .pages_enum import EndPoint
from .helpers import collate_index, event_dict_to_list, list_to_dict


class SportEightyHTTP:
    """ Contains all the big annoying functions so the main API file is nice and neat """

    def __init__(self, domain: str, return_dict: bool = True, debug_lvl: logging = logging.WARNING):
        self.http_session = requests.Session()
        self.domain: str = domain
        self.return_dict: bool = return_dict
        logging.basicConfig(level=debug_lvl)
        self.domain_env = self.pull_domain_env()
        self.standard_headers = self.load_standard_headers()

    def load_standard_headers(self):
        """ Standard header payload for each API request """
        headers = {"X-API-TOKEN": self.domain_env['SERVICES_API_PUBLIC_KEY'],
                   "authority": self.domain_env['RANKINGS_DOMAIN_URL'],
                   "accept": "application/json",
                   "Content-Type": "application/json"}
        return headers

    def app_data(self):
        """ Fetches OpenAPI server details """
        get_page = self.http_session.get(self.domain_env['CORE_SERVICE_API_URL'])
        return get_page.json()

    def pull_domain_env(self) -> dict:
        """ On both BWL and USAW sites, there is a JS dict needed for the API calls to work """
        get_page = requests.get(urljoin(self.domain, EndPoint.INDEX_PAGE.value), timeout=60)
        page_data = get_page.text
        reggie = re.compile(r"window.env = ({.*?});", re.DOTALL)
        match = reggie.search(page_data)
        if match:
            try:
                py_dict = json.loads(match.group(1))
                return py_dict
            except json.JSONDecodeError:
                return {}
        return {}

    def test_token(self, token: str):
        api_url = urljoin(self.domain_env['RANKINGS_DOMAIN_URL'], EndPoint.RANKINGS_INDEX.value)
        get_page = self.http_session.get(api_url, headers={"X-API-TOKEN": token})
        if get_page.status_code == 200:
            return True

    def test_core_api(self):
        api_url = "https://core.sport80.com/api/docs"
        get_page = self.http_session.get(api_url, headers=self.standard_headers)
        if get_page.ok:
            return get_page.json()

    def get_weight_class(self):
        api_url = urljoin(self.domain_env['RANKINGS_DOMAIN_URL'], EndPoint.RANKINGS_DATA.value)
        get_page = self.http_session.get(api_url, headers=self.standard_headers)
        if get_page.ok:
            return get_page.json()

    def get_ranking_index(self):
        """ Working """
        api_url = urljoin(self.domain_env['RANKINGS_DOMAIN_URL'], EndPoint.RANKINGS_INDEX.value)
        get_page = self.http_session.get(api_url, headers=self.standard_headers)
        if get_page.ok:
            return get_page.json()['cards']

    def __get_rankings_table(self, category):
        """ Simple GET call for the ranking category specified """
        api_url = urljoin(self.domain_env['RANKINGS_DOMAIN_URL'], EndPoint.rankings_url(category))
        get_page = self.http_session.get(api_url, headers=self.standard_headers)
        return get_page.json()

    def quick_ranking_search(self):
        """ Cycles through the API endpoint available for rankings table """
        start_cat_int = 1
        start_cat = self.__get_rankings_table(start_cat_int)
        err_msg = "An error occurred"
        available_end_points = {}
        while err_msg not in start_cat['title']:
            available_end_points.update({start_cat['title']: start_cat['data_url']})
            start_cat_int += 1
            start_cat = self.__get_rankings_table(start_cat_int)
        return available_end_points

    def get_rankings(self, a_date: str, z_date: str, additional_args=None) -> list[dict]:
        """ Returns a dict containing the rankings for the given date range """
        results = []
        api_url = urljoin(self.domain_env['RANKINGS_DOMAIN_URL'],
                          EndPoint.ALL_RANKINGS.value + "?p=0&l=1000&sort=&d=&s=")
        payload = {"date_range_start": a_date, "date_range_end": z_date}
        if additional_args:
            payload.update(additional_args)
        get_page = self.http_session.post(api_url, headers=self.standard_headers, json=payload)
        if get_page.ok:
            front_page = get_page.json()
            collated_pages = self.__collate_results(front_page, payload)
            results = [item for sublist in collated_pages.values() for item in sublist['data']]
        return results

    def get_ranking_filters(self):
        api_url = urljoin(self.domain_env['RANKINGS_DOMAIN_URL'], "/api/categories/rankings/table")
        get_page = self.http_session.get(api_url, headers=self.standard_headers)
        if get_page.ok:
            return get_page.json()

    def get_event_index(self, year: int) -> dict:
        """ Fetches the event index per year """
        api_url = urljoin(self.domain_env['RANKINGS_DOMAIN_URL'], EndPoint.EVENT_INDEX.value)
        payload = {"date_range_start": f"{year}-01-01", "date_range_end": f"{year}-12-31"}
        get_page = self.http_session.post(f"{api_url}?p=0&l=10000", headers=self.standard_headers,
                                          json=payload)
        if get_page.ok:
            page = get_page.json()
            if page['total'] > len(page['data']):
                raise RuntimeError(
                    f"Event index for {year}: got {len(page['data'])} of {page['total']}")
            return collate_index({0: page})

    def get_event_results(self, event_dict: dict):
        """ Uses the integer that follows the event url API """
        # todo: below line needs serious refactoring
        event_id: str = event_dict['action'][0]['route'].split('/')[-1]
        api_url = urljoin(self.domain_env['RANKINGS_DOMAIN_URL'],
                          EndPoint.event_results_url(event_id))
        get_page = self.http_session.post(api_url, headers=self.standard_headers)
        collated_pages = self.__collate_results(get_page.json())
        combined_data = collate_index(collated_pages)
        if get_page.ok and self.return_dict:
            return combined_data
        if get_page.ok and not self.return_dict:
            return event_dict_to_list(combined_data)

    def __collate_results(self, page_one: dict, payload: Optional[dict] = None) -> dict:
        """ Cycles through the passed dict and checks for a URL """
        all_pages = {0: page_one}
        current_page = page_one
        index = 1
        while current_page['next_page_url'] is not None:
            current_page = self.__next_page(current_page['next_page_url'], payload)
            all_pages[index] = current_page
            index = index + 1
        return all_pages

    def __next_page(self, next_url: str, payload: dict) -> dict:
        """ Designed around the events dict """
        get_page = self.http_session.post(next_url, headers=self.standard_headers, json=payload)
        if get_page.ok:
            return get_page.json()

    def get_lifter_data(self, lifter_id):
        """ Historical performance of a lifter  """
        api_url = urljoin(self.domain_env['RANKINGS_DOMAIN_URL'], EndPoint.lifter_url(lifter_id))
        get_page = self.http_session.post(api_url, headers=self.standard_headers)
        if get_page.ok:
            return self.__collate_results(get_page.json())

    def __rows(self, rows: list[dict]) -> Union[list, dict]:
        """ Shapes rows the same way as the event results: index dict, or header + rows """
        indexed = list_to_dict(rows)
        if self.return_dict or not rows:
            return indexed
        return event_dict_to_list(indexed)

    def get_upcoming_events(self) -> Union[list, dict]:
        """ Returns every event from today onwards """
        api_url = urljoin(self.domain, EndPoint.UPCOMING_EVENTS.value) + "?p=0&i=100"
        form = {"from_date": (None, date.today().isoformat())}
        rows = []
        while api_url:
            get_page = self.http_session.post(api_url, files=form)
            get_page.raise_for_status()
            page = get_page.json()
            rows.extend(page['data'])
            api_url = page['next_page_url']
        return self.__rows(rows)

    def get_start_list(self, event_id: str) -> Union[list, dict]:
        """ Returns a specific upcoming events start list """
        # The old report URL redirects to /public/events/<event>/entries/<stage>, which is the
        # only public place the stage id is exposed.
        entries_page = self.http_session.get(
            urljoin(self.domain, EndPoint.START_LIST.value + str(event_id)))
        entries_page.raise_for_status()
        api_url = urljoin(self.domain, urlsplit(entries_page.url).path.replace(
            "/public/events/", "/api/public/events/datatable/"))
        rows, page_no = [], 0
        while True:
            get_page = self.http_session.post(f"{api_url}?data=1&p={page_no}&l=100",
                                              json={"columns": [], "filters": {}})
            get_page.raise_for_status()
            page = get_page.json()
            rows.extend(page['data'])
            page_no += 1
            if not page['data'] or len(rows) >= int(page['total']):
                return self.__rows(rows)
