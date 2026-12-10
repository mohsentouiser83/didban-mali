"""Company letterhead identity: legal national ID, economic code and normalized logo."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from didban.schemas import CompanyInput, is_valid_legal_national_id

ROOT = Path(__file__).resolve().parents[3]
VALID_NID = "10101234565"


def test_legal_national_id_checksum():
    assert is_valid_legal_national_id(VALID_NID)
    assert not is_valid_legal_national_id("10101234567")
    assert not is_valid_legal_national_id("1010123456")
    assert not is_valid_legal_national_id("۱۰۱۰۱۲۳۴۵۶۵")


def test_company_input_normalizes_persian_digits_and_allows_clear():
    data = CompanyInput(name="الف", national_id="۱۰۱۰۱۲۳۴۵۶۵", economic_code="۴۱۱۱۱۱۱۱۱۱۱۱")
    assert data.national_id == VALID_NID
    assert data.economic_code == "411111111111"
    cleared = CompanyInput(name="الف", national_id="", economic_code="")
    assert cleared.national_id == "" and cleared.economic_code == ""
    omitted = CompanyInput(name="الف")
    assert omitted.national_id is None and omitted.logo is None


@pytest.mark.parametrize(
    "field,value",
    [("national_id", "10101234567"), ("national_id", "abc"), ("economic_code", "123"), ("economic_code", "12345678901a")],
)
def test_company_input_rejects_invalid_identity(field, value):
    with pytest.raises(ValidationError):
        CompanyInput(name="الف", **{field: value})


def test_company_identity_api(tmp_path):
    code = r"""
import base64, io
from uuid import uuid4
from fastapi.testclient import TestClient
from PIL import Image
from didban.api import app
from didban.config import settings
from didban.db import initialize, transaction
from didban.models import User
from didban.security import hasher
initialize()
with transaction() as db:
    db.add(User(name='مدیر', email='id@example.test', password_hash=hasher.hash('test-password-123'), installation_admin=True))
client = TestClient(app)
r = client.post('/api/v1/auth/login', json={'email': 'id@example.test', 'password': 'test-password-123'})
assert r.status_code == 200, r.text
csrf = r.json()['csrf']
def h(version=None):
    out = {'X-CSRF-Token': csrf, 'Idempotency-Key': str(uuid4()), 'Origin': settings.web_origin}
    if version is not None:
        out['If-Match'] = str(version)
    return out
r = client.post('/api/v1/companies', json={'name': 'شرکت هویت', 'national_id': '۱۰۱۰۱۲۳۴۵۶۵'}, headers=h())
assert r.status_code == 201, r.text
company = r.json()
assert company['national_id'] == '10101234565' and company['economic_code'] is None
base = '/api/v1/companies/' + company['id']

r = client.post('/api/v1/companies', json={'name': 'بد', 'national_id': '10101234567'}, headers=h())
assert r.status_code in (400, 422), r.text

buf = io.BytesIO(); Image.new('RGB', (900, 300), (10, 90, 200)).save(buf, format='JPEG')
upload = 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()
r = client.patch(base, json={'name': 'شرکت هویت', 'economic_code': '411111111111', 'logo': upload}, headers=h(company['version']))
assert r.status_code == 200, r.text
body = r.json()
assert body['national_id'] == '10101234565', 'omitted field must be kept'
assert body['economic_code'] == '411111111111'
assert body['logo'].startswith('data:image/png;base64,')
png = Image.open(io.BytesIO(base64.b64decode(body['logo'].split(',', 1)[1])))
assert png.format == 'PNG' and max(png.size) <= 512

for bad in ('data:image/png;base64,!!!', 'https://example.test/logo.png', 'data:image/png;base64,' + base64.b64encode(b'not an image').decode()):
    r = client.patch(base, json={'name': 'شرکت هویت', 'logo': bad}, headers=h(body['version']))
    assert r.status_code == 400, (bad, r.status_code, r.text)

r = client.patch(base, json={'name': 'شرکت هویت', 'logo': 'remove', 'national_id': ''}, headers=h(body['version']))
assert r.status_code == 200, r.text
final = r.json()
assert final['logo'] is None and final['national_id'] is None and final['economic_code'] == '411111111111'
detail = client.get(base).json()
assert detail['economic_code'] == '411111111111' and detail['role'] == 'owner'
print('OK')
"""
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(ROOT / "apps" / "api"), str(ROOT)]),
        "DIDBAN_DATABASE_URL": "sqlite:///" + str(tmp_path / "test.db"),
        "DIDBAN_STORAGE": str(tmp_path / "files"),
    }
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "OK" in result.stdout
