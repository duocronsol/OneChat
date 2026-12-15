import unittest
from types import SimpleNamespace
from onechat.workspace.mobile_oauth import REDIRECT, ROLES, SOFTWARE_ID, valid_client


class TestMobileOAuth(unittest.TestCase):
    def client(self, **overrides):
        data = dict(software_id=SOFTWARE_ID, client_id="client", name="client",
                    token_endpoint_auth_method="None", grant_type="Authorization Code",
                    response_type="Code", default_redirect_uri=REDIRECT,
                    redirect_uris=REDIRECT, scopes="all",
                    allowed_roles=[SimpleNamespace(role=r) for r in ROLES],
                    skip_authorization=0)
        data.update(overrides)
        return SimpleNamespace(**data)

    def test_exact_public_client(self):
        self.assertTrue(valid_client(self.client()))

    def test_reject_client_drift(self):
        for change in ({"redirect_uris": REDIRECT+" https://other.example"},
                       {"token_endpoint_auth_method":"Client Secret Basic"},
                       {"skip_authorization":1},
                       {"allowed_roles":[]}, {"scopes":"all openid"},
                       {"grant_type":"Implicit"}, {"client_id":"other"}):
            with self.subTest(change=change):
                self.assertFalse(valid_client(self.client(**change)))
