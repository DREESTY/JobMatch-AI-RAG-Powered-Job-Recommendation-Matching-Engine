"""The embedding model without PyTorch, for servers with little memory.

Runs the ONNX file that the authors of the model publish next to the PyTorch weights. It is
the same network, so vectors of both are interchangeable.
"""

import logging
import os
from pathlib import Path

import httpx
import numpy as np
from langchain_core.embeddings import Embeddings

logger = logging.getLogger(__name__)

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
# A fixed version, so that the vectors of all processes stay comparable.
_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
_FILES = {"model.onnx": "onnx/model.onnx", "tokenizer.json": "tokenizer.json"}
_MAX_TOKENS = 256  # the limit that sentence-transformers uses for this model


def download(directory: Path) -> Path:
    """Fetch the missing model files."""
    directory.mkdir(parents=True, exist_ok=True)
    for name, remote in _FILES.items():
        target = directory / name
        if target.exists():
            continue
        logger.info("Downloading %s of the embedding model", name)
        url = f"https://huggingface.co/{MODEL}/resolve/{_REVISION}/{remote}"
        temporary = target.with_suffix(".tmp")
        with httpx.stream("GET", url, follow_redirects=True, timeout=120) as response:
            response.raise_for_status()
            with temporary.open("wb") as file:
                for chunk in response.iter_bytes():
                    file.write(chunk)
        os.replace(temporary, target)
    return directory


class OnnxEmbeddings(Embeddings):
    def __init__(self, directory: Path, threads: int = 1):
        import onnxruntime
        from tokenizers import Tokenizer

        download(directory)
        self._tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self._tokenizer.enable_truncation(_MAX_TOKENS)
        self._tokenizer.enable_padding()
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False  # gives memory back after a large batch
        self._session = onnxruntime.InferenceSession(
            str(directory / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        encoded = self._tokenizer.encode_batch(texts)
        mask = np.array([item.attention_mask for item in encoded], dtype=np.int64)
        [tokens, *_] = self._session.run(
            None,
            {
                "input_ids": np.array([item.ids for item in encoded], dtype=np.int64),
                "attention_mask": mask,
                "token_type_ids": np.zeros_like(mask),
            },
        )
        # The model is trained with the mean of its token vectors, without the padding.
        weights = mask[:, :, None].astype(np.float32)
        vectors: list[list[float]] = (
            (tokens * weights).sum(axis=1) / np.maximum(weights.sum(axis=1), 1e-9)
        ).tolist()
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]
