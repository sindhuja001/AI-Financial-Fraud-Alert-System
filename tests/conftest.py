import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def model_dir(tmp_path_factory):
    """Train a small demo model once for the whole test session."""
    from scripts.train_model import train
    out = tmp_path_factory.mktemp("models")
    train(demo=True, out_dir=out, n_demo=12000)
    return out


@pytest.fixture()
def app(model_dir, tmp_path):
    from backend.app import create_app
    return create_app({
        "TESTING": True, "MODEL_DIR": str(model_dir), "DATABASE_PATH": str(tmp_path / "test.db"),
        "SECRET_KEY": "test-secret", "SEED_DEMO_DATA": False,
        "ADMIN_PASSWORD": "Admin@12345", "ANALYST_PASSWORD": "Analyst@12345", "VIEWER_PASSWORD": "Viewer@12345",
    })


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, user="admin", password=None):
    password = password or {"admin": "Admin@12345", "analyst": "Analyst@12345", "viewer": "Viewer@12345"}[user]
    return client.post("/api/auth/login", json={"username": user, "password": password})


@pytest.fixture()
def admin(client):
    assert login(client).status_code == 200
    return client
