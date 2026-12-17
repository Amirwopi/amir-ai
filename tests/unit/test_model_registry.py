import pytest

from app.inference import ModelCapabilities, ModelRegistration, ModelRegistry
from app.inference.errors import ProviderConfigurationError


def test_registry_rejects_duplicate_aliases():
    registry = ModelRegistry()
    registry.register(ModelRegistration(alias="a", identifier="model-a"))
    with pytest.raises(ProviderConfigurationError, match="already registered"):
        registry.register(ModelRegistration(alias="a", identifier="model-b"))


def test_registry_selects_active_model():
    registry = ModelRegistry()
    registry.register(
        ModelRegistration(
            alias="a",
            identifier="model-a",
            capabilities=ModelCapabilities(streaming=True),
        )
    )
    registry.register(ModelRegistration(alias="b", identifier="model-b"))

    assert registry.active.alias == "a"
    assert registry.select("b").identifier == "model-b"
    assert registry.active.alias == "b"
