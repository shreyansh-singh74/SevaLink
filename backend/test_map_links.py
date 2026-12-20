"""Offline map URL tests. No HTTP requests are made."""
import unittest
from unittest.mock import patch
from src.map_links import expand, matches_pin, safe_url


class MapLinkTest(unittest.TestCase):
    def test_points(self):
        place = "https://www.google.co.in/maps/place/Gate/@11,33,16z/data=!3d28.6!4d77.2!16sabc"
        self.assertTrue(matches_pin(place,28.6,77.2))
        self.assertFalse(matches_pin(place,11,33))
        self.assertTrue(matches_pin("https://maps.google.com/?q=28.6%2C77.2",28.6,77.2))
        self.assertTrue(matches_pin("https://www.google.com/maps/search/?api=1&query=28.6,77.2",28.6,77.2))
        self.assertFalse(matches_pin("https://www.google.com/maps/@28.6,77.2,15z",28.6,77.2))

    @patch("src.map_links.HTTPSConnection")
    def test_disallowed(self, connection):
        for url in ["http://maps.app.goo.gl/abc","https://evil.com/maps","https://maps.google.com@evil.com/",
                    "https://maps.app.goo.gl:443/abc","https://www.google.com/maps/../url",
                    "https://www.google.com/maps/%2e%2e/url","https://www.google.com/maps/dir/name",
                    "https://maps.app.goo.gl.evil.com/abc","https://goo.gl/abc","https://google.com/url"]:
            self.assertFalse(safe_url(url))
            with self.assertRaises(ValueError):
                expand(url)
        connection.assert_not_called()

    @patch("src.map_links.HTTPSConnection")
    def test_short(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 302
        response.getheader.return_value = "https://www.google.com/maps/place/Delhi/data=!3d28.6!4d77.2"
        self.assertTrue(matches_pin(expand("https://maps.app.goo.gl/xyz?share=1"),28.6,77.2))
        connection.return_value.request.assert_called_once_with("GET","/xyz",headers={"User-Agent":"BlanketRun/1.0"})
        response.getheader.return_value = "https://third-party.example/resource"
        with self.assertRaises(ValueError):
            expand("https://goo.gl/maps/xyz")
        self.assertEqual(connection.call_count,2)


if __name__ == "__main__":
    unittest.main()
