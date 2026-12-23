"""One GET helper shared by both APIs, with retries for temporary failures."""
import logging
import time

import requests

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
TIMEOUT_SECONDS = 30


def get_json(url: str, params: dict) -> dict:
    """GET a URL and return its JSON.

    Rate limits (429), server errors (5xx) and dropped connections are retried after
    1, 2, 4 and 8 seconds. Any other error is our mistake, so it fails right away.
    Error messages never include the request URL, because it contains the API key.
    """
    problem = ""
    for attempt in range(MAX_ATTEMPTS):
        if attempt:
            wait = 2 ** (attempt - 1)
            log.warning("%s: %s. Retrying in %ss", url, problem, wait)
            time.sleep(wait)
        try:
            response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
        except (requests.ConnectionError, requests.Timeout) as error:
            problem = type(error).__name__
            continue
        if response.ok:
            return response.json()
        problem = f"HTTP {response.status_code}"
        if response.status_code != 429 and response.status_code < 500:
            body = response.text[:500]
            if params.get("api_key"):
                body = body.replace(params["api_key"], "***")
            raise RuntimeError(f"{url} failed with {problem}: {body}")
    raise RuntimeError(f"{url} failed after {MAX_ATTEMPTS} attempts: {problem}")
