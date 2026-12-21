import pytest
from sqlalchemy import func, select

from app import create_owner, seed
from app.models import Clinic, User
from app.security import digest, hash_password, new_secret, verify_password

PASSWORD = "correct horse battery"


@pytest.fixture
def answers(monkeypatch):
    def set_answers(**values):
        defaults = {
            "CLINIC_NAME": "New Clinic",
            "OWNER_EMAIL": " Owner@New.Example ",
            "OWNER_PASSWORD": PASSWORD,
        }
        for name, value in (defaults | values).items():
            monkeypatch.setenv(name, value)

    set_answers()
    return set_answers


def test_creates_a_clinic_and_its_owner(db, answers, capsys):
    create_owner.main()
    user = db.scalar(select(User))
    assert (user.email, user.role, user.is_active) == ("owner@new.example", "owner", True)
    assert db.get(Clinic, user.clinic_id).name == "New Clinic"
    assert user.password_hash.startswith("$argon2id$")
    assert verify_password(user.password_hash, PASSWORD)
    assert PASSWORD not in capsys.readouterr().out


def test_a_used_email_creates_nothing(db, answers):
    create_owner.main()
    with pytest.raises(SystemExit, match="already in use"):
        create_owner.main()
    assert db.scalar(select(func.count()).select_from(Clinic)) == 1


@pytest.mark.parametrize(
    "bad", [{"OWNER_PASSWORD": "short-one"}, {"OWNER_EMAIL": "nobody"}, {"CLINIC_NAME": "a\tb"}]
)
def test_bad_answers_are_refused_without_repeating_them(db, answers, bad):
    answers(**bad)
    with pytest.raises(SystemExit) as error:
        create_owner.main()
    assert next(iter(bad.values())) not in str(error.value)
    assert db.scalar(select(func.count()).select_from(Clinic)) == 0


def test_seed_prints_a_working_login_once(db, capsys):
    seed.main()
    password = capsys.readouterr().out.split("password=")[1].split()[0]
    assert verify_password(db.scalar(select(User.password_hash)), password)
    seed.main()
    assert "password" not in capsys.readouterr().out


def test_password_and_secret_hashing():
    hashed = hash_password(PASSWORD)
    assert hashed != hash_password(PASSWORD)  # salted
    assert not verify_password(hashed, "wrong")
    assert not verify_password(None, PASSWORD)
    secret = new_secret("dva_")
    assert secret.startswith("dva_") and len(secret) > 40
    assert digest(secret) == digest(secret) != digest(new_secret("dva_"))
