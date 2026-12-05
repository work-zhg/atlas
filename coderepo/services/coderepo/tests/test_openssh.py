"""OpenSshPublicKey：解析、指纹和 ssh-keygen 一致、拒收私钥。"""

from __future__ import annotations

import base64
import hashlib

import pytest
from atlas_coderepo.errors import Invalid
from atlas_coderepo.keys import OpenSshPublicKey
from conftest import new_keypair
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def test_parse_ed25519_with_comment() -> None:
    public, _ = new_keypair()
    key = OpenSshPublicKey.parse(f"  {public} zhou@MacBook-Pro \n")
    assert key.type == "ssh-ed25519"
    assert key.comment == "zhou@MacBook-Pro"
    assert key.label() == "ED25519"
    blob = base64.b64decode(public.split()[1])
    expected = "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
    assert key.fingerprint() == expected


def test_rsa_label_has_bits() -> None:
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = (
        k.public_key()
        .public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
        .decode()
    )
    assert OpenSshPublicKey.parse(public).label() == "RSA 2048"


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("", "INVALID_PUBLIC_KEY"),
        ("ssh-ed25519", "INVALID_PUBLIC_KEY"),
        ("ssh-dss AAAAB3NzaC1kc3M=", "UNSUPPORTED_KEY_TYPE"),
        ("ssh-ed25519 !!!notbase64", "INVALID_PUBLIC_KEY"),
        # 类型写的是 rsa，正文其实是 ed25519
        (f"ssh-rsa {new_keypair()[0].split()[1]}", "INVALID_PUBLIC_KEY"),
    ],
)
def test_rejects_malformed(text: str, code: str) -> None:
    with pytest.raises(Invalid) as e:
        OpenSshPublicKey.parse(text)
    assert e.value.code == code


def test_rejects_private_key() -> None:
    _, private = new_keypair()
    with pytest.raises(Invalid) as e:
        OpenSshPublicKey.parse(private)
    assert e.value.code == "PRIVATE_KEY_REJECTED"
