import os, unittest, tempfile
from unittest.mock import patch
from fastapi.testclient import TestClient
from urllib.parse import parse_qs,urlsplit
from app import app
import z1blogs as z

class Blogs(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        e=patch.dict(os.environ,dict(Z1_ADMIN_USER="tester",Z1_ADMIN_PASSWORD="test-password",
            Z1_GOOGLE_CLIENT_ID="test", Z1_GOOGLE_CLIENT_SECRET="test",Z1_GOOGLE_REFRESH_TOKEN="fake",
            Z1_BLOGS_DB=d.name+"/test.db",Z1_BLOGGER_POP="123",Z1_WP_TOKEN_POP="fake",Z1_BLOGS_LIVE="yes"))
        e.start()
        self.addCleanup(e.stop)
        self.c=TestClient(app,base_url=z.BASE,follow_redirects=False)
        self.c.auth=("tester","test-password")
        self.c.headers["X-Z1-Blogs"]="1"
        self.p=dict(id="article",title="Teste",content="<p>texto</p>",blog="pop")
        mock=patch("z1blogs.api",return_value={"access_token":"fake","id":"1"})
        self.api=mock.start()
        self.addCleanup(mock.stop)
    def post(self):
        return self.c.post("/blogs/posts",json=self.p)
    def test_private(self):
        self.assertEqual(self.c.get("/blogs").status_code,200)
        self.c.auth=None
        self.assertEqual(self.post().status_code,303)
        self.assertEqual(self.c.get("/healthz").status_code,200)
    def test_state(self):
        r=self.c.get("/blogs/connect/google")
        state=parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
        url="/blogs/callback/google?code=fake&state="
        self.assertEqual(self.c.get(url+"bad").status_code,400)
        self.api.assert_not_called()
        self.api.return_value={"refresh_token":"fake"}
        self.assertEqual(self.c.get(url+state).status_code,200)
        self.assertEqual(self.c.get(url+state).status_code,400)
    def test_draft(self):
        self.assertEqual(self.post().status_code,200)
        self.assertIn("isDraft=true",self.api.call_args_list[1].args[0])
        self.assertEqual(self.post().status_code,200)
        self.assertEqual(self.api.call_count,4)
    def test_pop(self):
        self.p["mode"]="publish"
        self.assertEqual(self.post().status_code,200)
        self.assertIn("isDraft=false",self.api.call_args_list[1].args[0])
        self.assertEqual(self.api.call_args.kwargs["form"]["status"],"draft")
    def test_partial(self):
        del os.environ["Z1_WP_TOKEN_POP"]
        self.assertEqual(self.post().json()["detail"]["blogger"]["id"],"1")
        os.environ["Z1_WP_TOKEN_POP"]="fake"
        self.assertEqual(self.post().status_code,200)
        self.assertEqual(self.api.call_count,4)
    def test_lock(self):
        os.environ["Z1_BLOGS_LIVE"]="no"
        self.p.update(mode="publish",target="blogger")
        self.assertEqual(self.post().json()["detail"]["blogger"]["code"],403)
        self.api.assert_not_called()
