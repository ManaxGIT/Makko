from threading import Lock
from typing import Any


class ProductEmbeddingUnavailable(RuntimeError):
    pass


_MODEL_LOCK = Lock()
_MODEL: Any | None = None
_MODEL_NAME: str | None = None


def build_product_embedding_text(row: dict[str, Any]) -> str:
    parts = [str(row["name"]).strip()]
    if row.get("brand"):
        parts.append(f"Thương hiệu: {row['brand']}")
    categories = row.get("category_names")
    if isinstance(categories, list) and categories:
        parts.append("Danh mục: " + ", ".join(str(item) for item in categories))
    package = row.get("package_size_raw")
    if package and str(package).casefold() not in str(row["name"]).casefold():
        parts.append(f"Quy cách: {package}")
    return ". ".join(part for part in parts if part)


def _load_model(model_name: str) -> Any:
    global _MODEL, _MODEL_NAME
    with _MODEL_LOCK:
        if _MODEL is not None and _MODEL_NAME == model_name:
            return _MODEL

        try:
            from FlagEmbedding import BGEM3FlagModel
        except ImportError as error:
            raise ProductEmbeddingUnavailable(
                "Product search embeddings are unavailable; install the API vector-search extra."
            ) from error

        try:
            _MODEL = BGEM3FlagModel(model_name, use_fp16=False)
            _MODEL_NAME = model_name
            return _MODEL
        except (OSError, ValueError) as error:
            raise ProductEmbeddingUnavailable(
                "BGE-M3 is not available locally. Prepare the model before searching products."
            ) from error


def embed_texts(texts: list[str], model_name: str) -> list[list[float]]:
    model = _load_model(model_name)
    with _MODEL_LOCK:
        output = model.encode(
            texts,
            return_dense=True,
            return_sparse=False,
            return_colbert_vecs=False,
        )
    return output["dense_vecs"].tolist()
