
from types import SimpleNamespace

import pytest

from app.knowledge import embedding_service


class FakeVectors:
    """Mimic the NumPy array returned by SentenceTransformer.encode()."""

    def __init__(self, values):
        self.values = values

    def tolist(self):
        return self.values


@pytest.fixture(autouse=True)
def clear_model_cache():
    cached_get_model = embedding_service._get_model
    cached_get_model.cache_clear()
    yield
    cached_get_model.cache_clear()


def test_empty_documents_do_not_load_model(monkeypatch):
    def fail_if_called():
        raise AssertionError("Model should not load for empty documents")

    monkeypatch.setattr(embedding_service, "_get_model", fail_if_called)

    assert embedding_service.embed_documents([]) == []


def test_empty_queries_do_not_load_model(monkeypatch):
    def fail_if_called():
        raise AssertionError("Model should not load for empty queries")

    monkeypatch.setattr(embedding_service, "_get_model", fail_if_called)

    assert embedding_service.embed_queries([]) == []


def test_embed_documents_uses_configured_batch_settings(monkeypatch):
    calls = []

    class FakeModel:
        def encode(self, texts, **kwargs):
            calls.append((texts, kwargs))
            return FakeVectors([
                [0.1, 0.2],
                [0.3, 0.4],
            ])

    monkeypatch.setattr(
        embedding_service,
        "get_settings",
        lambda: SimpleNamespace(
            embedding_batch_size=7,
            embedding_dimensions=2,
        ),
    )
    monkeypatch.setattr(
        embedding_service,
        "_get_model",
        lambda: FakeModel(),
    )

    result = embedding_service.embed_documents(
        ["Document A", "Document B"]
    )

    assert result == [
        [0.1, 0.2],
        [0.3, 0.4],
    ]

    assert calls[0][0] == ["Document A", "Document B"]
    assert calls[0][1]["batch_size"] == 7
    assert calls[0][1]["normalize_embeddings"] is True
    assert calls[0][1]["show_progress_bar"] is False


def test_embed_query_applies_query_prefix(monkeypatch):
    calls = []

    class FakeModel:
        def encode(self, text, **kwargs):
            calls.append((text, kwargs))
            return FakeVectors([0.1, 0.2, 0.3])

    monkeypatch.setattr(
        embedding_service,
        "get_settings",
        lambda: SimpleNamespace(embedding_dimensions=3),
    )
    monkeypatch.setattr(
        embedding_service,
        "_get_model",
        lambda: FakeModel(),
    )

    result = embedding_service.embed_query(
        "What is the payment term?"
    )

    assert result == [0.1, 0.2, 0.3]
    assert calls[0][0] == (
        embedding_service.QUERY_PREFIX
        + "What is the payment term?"
    )
    assert calls[0][1]["normalize_embeddings"] is True
    assert calls[0][1]["show_progress_bar"] is False


def test_embed_queries_applies_prefix_and_preserves_order(monkeypatch):
    calls = []

    class FakeModel:
        def encode(self, texts, **kwargs):
            calls.append((texts, kwargs))
            return FakeVectors([
                [0.1, 0.2],
                [0.3, 0.4],
            ])

    monkeypatch.setattr(
        embedding_service,
        "get_settings",
        lambda: SimpleNamespace(
            embedding_batch_size=8,
            embedding_dimensions=2,
        ),
    )
    monkeypatch.setattr(
        embedding_service,
        "_get_model",
        lambda: FakeModel(),
    )

    questions = ["Question A", "Question B"]
    result = embedding_service.embed_queries(questions)

    assert result == [
        [0.1, 0.2],
        [0.3, 0.4],
    ]

    assert calls[0][0] == [
        embedding_service.QUERY_PREFIX + "Question A",
        embedding_service.QUERY_PREFIX + "Question B",
    ]
    assert calls[0][1]["batch_size"] == 8
    assert calls[0][1]["normalize_embeddings"] is True
    assert calls[0][1]["show_progress_bar"] is False


def test_embedding_model_is_cached(monkeypatch):
    calls = []

    class FakeModel:
        pass

    def fake_sentence_transformer(name):
        calls.append(name)
        return FakeModel()

    monkeypatch.setattr(
        embedding_service,
        "SentenceTransformer",
        fake_sentence_transformer,
    )
    monkeypatch.setattr(
        embedding_service,
        "get_settings",
        lambda: SimpleNamespace(
            embedding_model="test-model",
        ),
    )

    first = embedding_service._get_model()
    second = embedding_service._get_model()

    assert first is second
    assert calls == ["test-model"]


@pytest.mark.parametrize(
    ("method_name", "input_value"),
    [
        ("embed_documents", ["Document A"]),
        ("embed_query", "Question A"),
        ("embed_queries", ["Question A"]),
    ],
)
def test_embedding_rejects_wrong_dimensions(
    monkeypatch,
    method_name,
    input_value,
):
    class FakeModel:
        def encode(self, texts, **kwargs):
            return FakeVectors([[0.1, 0.2]])

    monkeypatch.setattr(
        embedding_service,
        "get_settings",
        lambda: SimpleNamespace(
            embedding_batch_size=8,
            embedding_dimensions=384,
        ),
    )
    monkeypatch.setattr(
        embedding_service,
        "_get_model",
        lambda: FakeModel(),
    )

    method = getattr(embedding_service, method_name)

    with pytest.raises(ValueError, match="dimension"):
        method(input_value)
