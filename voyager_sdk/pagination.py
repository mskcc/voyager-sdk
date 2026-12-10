import requests
from config import Config
from auth import Authenticator
from exceptions.base_exceptions import ConfigurationException
from exceptions.auth_exceptions import JWTTokenExpiredException, AuthenticationException


class VoyagerAPIIterator(object):

    config = Config()

    def __init__(
        self,
        base_url,
        params=None,
        result_class=None,
        page_param="page",
        next_page_param="next",
        per_page_param="page_size",
        per_page=10,
        results="results",
    ):
        """
        Initialize the iterator.

        :param base_url: The base URL of the API endpoint.
        :param params: Additional query parameters for the API request.
        :param page_param: The query parameter name for the page number.
        :param per_page_param: Query parameter for the number of items per page.
        :param per_page: The number of items to fetch per page.
        """
        self.base_url = base_url
        self.params = params or {}
        self.result_class = result_class
        self.page_param = page_param
        self.per_page_param = per_page_param
        self.per_page = per_page
        self.current_page = 1
        self.next_page_param = next_page_param
        self.current_items = []
        self.results = results
        self.count = 0
        self.has_more = True

    def __iter__(self):
        """Make the class iterable."""
        return self

    def __next__(self):
        """Fetch the next item from the API."""
        if not self.current_items and not self.has_more:
            raise StopIteration

        if not self.current_items:
            self._fetch_next_page()

        if self.current_items:
            return self.current_items.pop(0)
        else:
            raise StopIteration

    def _fetch_next_page(self):
        """Fetch the next page of items from the API."""
        params = {
            **self.params,
            self.page_param: self.current_page,
            self.per_page_param: self.per_page,
        }
        try:
            auth = Authenticator.get_auth()
        except JWTTokenExpiredException:
            raise AuthenticationException(f"Failed to authenticate for {self.base_url}")
        except AuthenticationException:
            raise AuthenticationException(f"Failed to authenticate for {self.base_url}")
        if auth["type"] == "JWT":
            authorization = {"Authorization": f"Bearer {self.config.auth_token}"}
        elif auth["type"] == "SERVICE":
            authorization = {"Authorization": f"Token {self.config.service_token}"}
        else:
            raise ConfigurationException(f"Unknown mode: {self.config.mode}")
        response = requests.get(self.base_url, headers=authorization, params=params)
        response.raise_for_status()
        data = response.json()
        self.count = data["count"]
        if self.result_class:
            self.current_items = [
                self.result_class.from_json(f) for f in data.get(self.results, [])
            ]
        else:
            self.current_items = data.get(self.results, [])
        self.current_page += 1
        self.has_more = data.get(
            self.next_page_param
        ) is not None and self.current_page <= data.get("count")
