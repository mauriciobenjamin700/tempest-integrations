"""The payer's document in a Mercado Pago order: number and type.

A CNPJ may carry letters since July 2026. Counting only the digits of a
document dropped them, so the order went out with another number, and a CNPJ
with three letters left eleven digits and was labelled as a CPF.
"""

from __future__ import annotations

import pytest

from tempest_integrations.payment import PixPayer
from tempest_integrations.payment.adapters._mercado_pago_mapping import _payer


@pytest.mark.parametrize(
    ("tax_id", "number", "kind"),
    [
        pytest.param("529.982.247-25", "52998224725", "CPF", id="masked-cpf"),
        pytest.param("52998224725", "52998224725", "CPF", id="bare-cpf"),
        pytest.param("11.222.333/0001-81", "11222333000181", "CNPJ", id="cnpj"),
        pytest.param(
            "12.ABC.345/01DE-35",
            "12ABC34501DE35",
            "CNPJ",
            id="five-letters",
        ),
        pytest.param("12abc34501de35", "12ABC34501DE35", "CNPJ", id="lower-case"),
        pytest.param("A1B2C3D4000193", "A1B2C3D4000193", "CNPJ", id="four-letters"),
        pytest.param("ABC12345000110", "ABC12345000110", "CNPJ", id="three-letters"),
    ],
)
def test_a_valid_document_goes_out_whole_with_its_type(
    tax_id: str, number: str, kind: str
) -> None:
    """Letters reach the provider, and the type is never guessed from digits.

    Args:
        tax_id (str): The document as the service has it.
        number (str): What the order must carry.
        kind (str): The type the order must carry.
    """
    block = _payer(PixPayer(tax_id=tax_id))

    assert block["identification"] == {"number": number, "type": kind}


@pytest.mark.parametrize(
    ("tax_id", "identification"),
    [
        pytest.param(
            "111.111.111-11",
            {"number": "11111111111", "type": "CPF"},
            id="eleven-digits",
        ),
        pytest.param(
            "11.111.111/1111-11",
            {"number": "11111111111111", "type": "CNPJ"},
            id="fourteen-digits",
        ),
        pytest.param("123.456", {"number": "123456"}, id="another-length"),
        pytest.param(
            "ABC.123.45/6789-01",
            {"number": "ABC12345678901"},
            id="letters-that-do-not-check",
        ),
    ],
)
def test_a_document_that_does_not_check_is_left_for_the_provider_to_refuse(
    tax_id: str, identification: dict[str, str]
) -> None:
    """Nothing is dropped from it, and no type is invented for letters.

    Args:
        tax_id (str): A document whose check digits do not match.
        identification (dict[str, str]): What the order carries.
    """
    assert _payer(PixPayer(tax_id=tax_id))["identification"] == identification
