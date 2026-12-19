import unittest
from unittest.mock import patch

from fetch_releases import process, summarize


def release(tag, day, **flags):
    return dict(tag_name=tag, published_at=f"2026-01-{day:02}T00:00:00Z",
                assets=[dict(download_count=5)], **flags)


class Releases(unittest.TestCase):
    def test_separate_channels(self):
        data = summarize([release("rc", 4, prerelease=True), release("new", 3),
                          release("draft", 5, draft=True), release("old", 2)])
        self.assertEqual(data["stable_release"]["tag"], "new")
        self.assertEqual(data["latest_release"]["tag"], "rc")
        self.assertTrue(data["latest_release"]["prerelease"])
        self.assertEqual(data["downloads"], 15)

    def test_without_stable(self):
        self.assertIsNone(summarize([])["latest_release"])
        self.assertIsNone(summarize([release("draft", 1, draft=True)])["latest_release"])
        self.assertIsNone(summarize([release("rc", 1, prerelease=True)])["stable_release"])

    def test_older_preview(self):
        data = summarize([release("beta", 2, prerelease=True), release("v1", 3)])
        self.assertEqual(data["latest_release"], data["stable_release"])

    def test_unavailable_repo_does_not_block_other_entries(self):
        for code in (404, 451):
            with patch("fetch_releases.api_get", return_value=(code, None)):
                entry = process({"repo": "owner/project"})
                self.assertIsNone(entry["latest_release"])
                self.assertIsNone(entry["stable_release"])

    @patch("fetch_releases.api_get", side_effect=[
        (200, [release("rc", 4, prerelease=True)] * 100), (200, [release("v1", 1)])])
    def test_stable_release_on_second_page(self, _):
        entry = process({"repo": "owner/project"})
        self.assertEqual(entry["latest_release"]["tag"], "rc")
        self.assertEqual(entry["stable_release"]["tag"], "v1")
        self.assertEqual(entry["downloads"], 505)

    @patch("fetch_releases.api_get", side_effect=[(200, [release("preview", 3)]*100), (429, None)])
    def test_incomplete_response_does_not_replace_data(self, _):
        entry = {"repo": "owner/project", "downloads": 1000}
        with self.assertRaises(RuntimeError):
            process(entry)
        self.assertEqual(entry["downloads"], 1000)
