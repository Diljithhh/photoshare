import unittest

from fastapi.testclient import TestClient

from demo import MAX_IMAGE_BYTES, create_app


class DemoFlowTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app())
        self.addCleanup(self.client.close)

    def upload(self, files, event="demo"):
        return self.client.post(
            "/api/v1/upload-multiple-photos",
            data={"event_id": event},
            files=[("files", file) for file in files],
        )

    def create_session(self):
        upload = self.upload([("sample.png", b"sample", "application/octet-stream")])
        self.assertEqual(upload.status_code, 200)
        photo = upload.json()["uploaded_files"][0]["file_url"]
        response = self.client.post(
            "/api/v1/session/create", json={"event_id": "demo", "photo_urls": [photo]}
        )
        self.assertEqual(response.status_code, 200)
        session = response.json()
        self.assertEqual(session["session_link"], f"http://localhost:3000/session/{session['session_id']}")
        return f"/api/v1/session/{session['session_id']}", session["password"], photo

    def test_upload_create_unlock_view_and_select(self):
        session, password, photo = self.create_session()
        self.assertEqual(self.client.get(f"{session}/photos").status_code, 401)
        self.assertEqual(
            self.client.post(f"{session}/auth", json={"password": password + "wrong"}).status_code, 401
        )
        auth = self.client.post(f"{session}/auth", json={"password": password})
        self.assertEqual(auth.status_code, 200)
        headers = {"Authorization": f"Bearer {auth.json()['access_token']}"}
        self.assertEqual(self.client.get(f"{session}/photos", headers=headers).json(), {"photos": [photo]})
        image = self.client.get(photo)
        self.assertEqual(image.headers["content-type"], "image/png")
        self.assertEqual(image.content, b"sample")
        saved = self.client.post(f"{session}/select", headers=headers, json={"photos": [photo]})
        self.assertEqual(saved.json(), {"success": True, "message": "Successfully selected 1 photos"})
        self.assertEqual(
            self.client.post(f"{session}/select", headers=headers, json={"photos": ["unknown"]}).status_code,
            400,
        )
        other_session, _, _ = self.create_session()
        self.assertEqual(self.client.get(f"{other_session}/photos", headers=headers).status_code, 403)

    def test_upload_rejects_empty_unsupported_and_oversized_files(self):
        for filename, data, expected in [
            ("empty.png", b"", 400),
            ("notes.txt", b"text", 415),
            ("large.jpg", b"x" * (MAX_IMAGE_BYTES + 1), 413),
        ]:
            with self.subTest(filename=filename):
                response = self.upload([(filename, data, "application/octet-stream")])
                self.assertEqual(response.status_code, expected)

    def test_create_session_rejects_unknown_urls_and_wrong_event(self):
        upload = self.upload([("sample.png", b"sample", "image/png")], event="first")
        photo = upload.json()["uploaded_files"][0]["file_url"]
        for urls in [[], [photo], ["https://example.invalid/sample.png"]]:
            response = self.client.post(
                "/api/v1/session/create", json={"event_id": "second", "photo_urls": urls}
            )
            self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
