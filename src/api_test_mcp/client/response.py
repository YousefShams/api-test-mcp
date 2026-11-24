"""What the API answered: the status, the headers, the text, and the text read as JSON."""

import json


class Response:
    """What the API answered: the status, the headers, the text, and the text read as JSON (None if it is not JSON)."""

    def __init__(self, method, url, status, headers, text):
        """Keeps the parts of an answer and reads its text as JSON."""
        self.method, self.url, self.status, self.headers, self.text = method, url, status, headers, text
        try:
            self.json = json.loads(text) if text.strip() else None
        except ValueError:
            self.json = None

    @property
    def ok(self):
        """True for any 2xx status."""
        return 200 <= self.status < 300
